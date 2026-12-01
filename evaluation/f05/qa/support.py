from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import tempfile
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from app.rag.models import ModelSpec
from app.rag.schema import migrate

ROOT: Final = Path(__file__).resolve().parents[3]
EVIDENCE: Final = ROOT / "data" / "f05-qa-20261123-a"
ROWS: Final = (
    (1, 1, "P5-350 usb3 电机旋转方向"),
    (2, 1, "P5-35 电机过热保护 检查散热风扇"),
    (3, 2, "P5.35 电机过热保护 检查散热风扇"),
    (4, 1, "P5-36 电机过热排查"),
    (5, 2, "thermal motor cooling"),
    (6, 2, "usb3 literal word motor"),
)


def case_directory(name: str) -> Path:
    directory = EVIDENCE / os.getenv("F05_QA_RUN", "candidate-1")
    directory.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=name + "-", dir=directory))


def create_database(directory: Path, rows: Sequence[tuple[int, int, str]] = ROWS,
                    *, migrated: bool = True) -> Path:
    database = directory / "fixture.db"
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.executescript("""
            CREATE TABLE documents(id INTEGER PRIMARY KEY, title TEXT NOT NULL,
                path TEXT NOT NULL UNIQUE, category TEXT, file_type TEXT,
                file_mtime REAL, file_size INTEGER, updated_at TEXT);
            CREATE TABLE chunks(id INTEGER PRIMARY KEY, document_id INTEGER NOT NULL,
                chunk_index INTEGER NOT NULL, content TEXT NOT NULL, source_info TEXT);
            CREATE VIRTUAL TABLE chunks_fts USING fts5(content,chunk_id UNINDEXED,document_id UNINDEXED);
            INSERT INTO documents VALUES(1,'QA manual A','fixture-a.txt','alpha','txt',0,0,'');
            INSERT INTO documents VALUES(2,'QA manual B','fixture-b.txt','beta','txt',0,0,'');
        """)
        conn.executemany("INSERT INTO chunks VALUES(?,?,0,?,NULL)", rows)
        conn.executemany("INSERT INTO chunks_fts VALUES(?,?,?)",
                         ((content, identity, document) for identity, document, content in rows))
    if migrated:
        migrate(database)
    return database


def oracle_spec(**changes: str | int) -> ModelSpec:
    values = {"name": "QA manual mathematics only", "revision": "qa-oracle-v1",
              "library_version": "no-model-executed", "directory": "", "files": (),
              "dimension": 2, "chunk_signature": "qa-original-fixture"}
    values.update(changes)
    return ModelSpec.model_validate(values)


@dataclass(frozen=True, slots=True)
class ConstantOracle:
    spec: ModelSpec

    def embed(self, texts: Sequence[str], *, query: bool = False) -> tuple[tuple[float, ...], ...]:
        return tuple((1.0,) + (0.0,) * (self.spec.dimension - 1) for _text in texts)


def file_sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save_json(path: Path, value: Sequence[str] | dict) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def python_command(*arguments: str) -> list[str]:
    return [str(ROOT / ".venv" / "Scripts" / "python.exe"), "-X", "utf8", *arguments]


def run_python(*arguments: str, timeout: float = 60) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(python_command(*arguments), cwd=ROOT, env=environment,
                          capture_output=True, text=True, encoding="utf-8", timeout=timeout, check=False)
