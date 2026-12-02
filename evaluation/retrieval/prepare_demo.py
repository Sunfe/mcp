from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Final

import typer

from app.rag.schema import migrate
from evaluation.artifacts import sha256
from evaluation.database import snapshot_database
from evaluation.models import Category, Query

CONTENTS: Final = (
    "P5-35 controls motor thermal protection. 电机过热保护：先检查散热风扇。",
    "P5-350 controls acceleration. 加速时间设置与过热保护不同。",
    "P5-36 controls motor direction. 电机旋转方向设置。",
    "Inspect the cooling fan when the motor overheats. 电机过热时检查散热风扇。",
    "MODEL-A rated current table: 2A. MODEL-B current: 5A.",
)


def prepare(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=False)
    database = directory / "demo.db"
    with closing(sqlite3.connect(database)) as conn:
        conn.executescript("CREATE TABLE documents(id INTEGER PRIMARY KEY,title TEXT,path TEXT,category TEXT,file_type TEXT,file_size INTEGER,updated_at TEXT); CREATE TABLE chunks(id INTEGER PRIMARY KEY,document_id INTEGER,chunk_index INTEGER,content TEXT,source_info TEXT); CREATE VIRTUAL TABLE chunks_fts USING fts5(content,chunk_id UNINDEXED,document_id UNINDEXED); INSERT INTO documents VALUES(1,'original synthetic manual','synthetic.txt','synthetic','txt',0,'');")
        for identity, content in enumerate(CONTENTS, 1):
            conn.execute("INSERT INTO chunks VALUES(?,1,?,?,'')", (identity, identity-1, content))
            conn.execute("INSERT INTO chunks_fts VALUES(?,?,1)", (content, identity))
        conn.commit()
    migrate(database)
    with snapshot_database(database) as snapshot:
        corpus = sha256(snapshot)
    examples: tuple[tuple[str, str, Category, tuple[int, ...]], ...] = (
        ("exact", "P5-35", "parameter", (1,)),
        ("zh", "如何排查电机过热", "chinese", (1, 4)),
        ("synonym", "How do I diagnose an overheating drive?", "chinese", (1, 4)),
        ("similar", "P5-350", "similar_model", (2,)),
        ("table", "MODEL-A 2A", "table", (5,)),
        ("none", "quantum banana actuator", "no_answer", ()),
    )
    queries = tuple(Query(query_id=identity, query=text, category=category, split="dev", origin="synthetic",
        corpus_id=corpus, answerable=bool(relevant), relevant_chunk_ids=relevant, label_status="complete")
        for identity, text, category, relevant in examples)
    held = Query(query_id="held-thermal", query="motor thermal protection", category="parameter", split="holdout",
                 origin="synthetic", corpus_id=corpus, answerable=True, relevant_chunk_ids=(1,), label_status="complete")
    with (directory / "queries.jsonl").open("x", encoding="utf-8") as stream:
        stream.write("\n".join(query.model_dump_json() for query in (*queries, held)) + "\n")


def main(output_directory: Path = typer.Option(...)) -> None:
    prepare(output_directory)
    typer.echo("original synthetic fixture; no embedding model included")


if __name__ == "__main__":
    typer.run(main)
