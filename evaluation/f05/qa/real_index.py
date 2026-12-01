from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import sqlite3
import struct
import subprocess
from contextlib import closing
from pathlib import Path
from time import perf_counter

from app.rag.models import load_spec
from evaluation.database import snapshot_database
from evaluation.f05.qa.real_fixture import QUESTIONS
from evaluation.f05.qa.support import ROOT, file_sha, python_command, save_json


def prepare_index(directory: Path, embedding_manifest: Path) -> None:
    fixture = json.loads((directory / "fixture-definition.json").read_bytes())
    database = Path(fixture["database"])
    if database.exists():
        raise FileExistsError(database)
    environment = {**os.environ, "DB_PATH": str(database), "RAW_DIR": fixture["raw"],
                   "RAW_DIRS_FILE": fixture["directories_file"], "CHUNK_SIZE": "800", "CHUNK_OVERLAP": "100",
                   "PYTHONDONTWRITEBYTECODE": "1", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
    commands = []
    for label, arguments in (("ingest", ("-m", "app.ingest")),
                             ("migrate", ("-m", "app.rag", "migrate", "--database", str(database))),
                             ("index", ("-m", "app.rag", "index", "--database", str(database),
                                        "--manifest", str(embedding_manifest.resolve()), "--publish"))):
        command = python_command(*arguments)
        started = perf_counter()
        result = subprocess.run(command, cwd=ROOT, env=environment, capture_output=True,
                                text=True, encoding="utf-8", timeout=600, check=False)
        commands.append({"label": label, "command": command, "exit_code": result.returncode,
                         "seconds": perf_counter() - started})
        (directory / f"{label}.stdout.txt").write_text(result.stdout, encoding="utf-8")
        (directory / f"{label}.stderr.txt").write_text(result.stderr, encoding="utf-8")
        save_json(directory / "actual-index-commands.json", commands)
        if result.returncode:
            raise AssertionError(f"actual {label} command failed; preserved stdout/stderr in {directory}")
    spec = load_spec(embedding_manifest)
    with closing(sqlite3.connect(database)) as conn:
        active = conn.execute("SELECT active_model_key FROM rag_state").fetchone()[0]
        rows = conn.execute("SELECT c.id,d.path,c.content,v.content_sha256,v.vector FROM chunks c JOIN documents d ON d.id=c.document_id LEFT JOIN rag_vectors v ON c.id=v.chunk_id AND v.model_key=? ORDER BY c.id", (spec.key,)).fetchall()
        builds = conn.execute("SELECT id,source_generation,status,written,failed,stale,provenance_json FROM rag_builds ORDER BY id").fetchall()
    if active != spec.key or len(rows) != len(fixture["documents"]):
        raise AssertionError("actual indexed corpus or active model differs from the fixture")
    stored_vectors = []
    chunks_by_path: dict[str, list[int]] = {}
    for identity, path, content, content_sha, blob in rows:
        chunks_by_path.setdefault(path, []).append(identity)
        if content_sha != hashlib.sha256(content.encode("utf-8")).hexdigest() or blob is None:
            raise AssertionError("actual persisted vector lacks the current source content binding")
        if len(blob) != spec.dimension * 4:
            raise AssertionError("actual persisted vector has a mismatched float32 dimension")
        vector = struct.unpack("<" + str(spec.dimension) + "f", blob)
        norm = math.sqrt(sum(value * value for value in vector))
        if any(not math.isfinite(value) for value in vector) or not math.isclose(norm, 1, abs_tol=1e-5):
            raise AssertionError("actual persisted vector is nonfinite or not L2 normalized")
        stored_vectors.append({"chunk_id": identity, "source_path": path, "content_sha256": content_sha,
                               "vector_sha256": hashlib.sha256(blob).hexdigest(), "dimension": len(vector), "norm": norm})
    expected_paths = {str((directory / document["relative_path"]).resolve()) for document in fixture["documents"]}
    if set(chunks_by_path) != expected_paths or any(len(identities) != 1 for identities in chunks_by_path.values()):
        raise AssertionError("actual indexing omitted or duplicated an original fixture document")
    if not builds or any(build[2] != "complete" or build[4:6] != (0, 0) or build[6] is None for build in builds):
        raise AssertionError("actual build did not complete with current provenance")
    expected_sources = {name: file_sha(ROOT / name) for name in
                        ("app/config.py", "app/parsers.py", "app/ingest.py", "app/sources.py")}
    for build in builds:
        provenance = json.loads(build[6])
        if (provenance["chunk_size"], provenance["chunk_overlap"], provenance["source_generation"]) != (800, 100, build[1]):
            raise AssertionError("actual indexed build lacks its actual chunk settings or generation")
        if provenance["sources_sha256"] != expected_sources:
            raise AssertionError("actual indexed build lacks the current parser/ingest/scanner source binding")
    frozen = directory / "frozen.db"
    with snapshot_database(database) as copied:
        shutil.copyfile(copied, frozen)
    corpus_id = file_sha(frozen)
    document_chunks = {document["key"]: chunks_by_path[str((directory / document["relative_path"]).resolve())][0]
                       for document in fixture["documents"]}
    questions = [{"query_id": question.query_id, "query": question.query, "category": question.category,
                  "split": question.split, "origin": "synthetic", "corpus_id": corpus_id,
                  "answerable": bool(question.relevant_documents), "label_status": "complete",
                  "relevant_chunk_ids": [document_chunks[key] for key in question.relevant_documents]}
                 for question in QUESTIONS]
    query_file = directory / "queries.jsonl"
    query_file.write_text("\n".join(json.dumps(question, ensure_ascii=False) for question in questions) + "\n", encoding="utf-8")
    save_json(directory / "actual-index-evidence.json", {"database": str(database), "database_sha256": file_sha(database),
              "frozen": str(frozen), "corpus_id": corpus_id, "query_sha256": file_sha(query_file),
              "embedding_manifest_sha256": file_sha(embedding_manifest), "model_key": spec.key,
              "stored_vectors": stored_vectors, "builds": builds, "commands": commands})


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", required=True, type=Path)
    parser.add_argument("--embedding-manifest", required=True, type=Path)
    arguments = parser.parse_args()
    prepare_index(arguments.fixture.resolve(), arguments.embedding_manifest.resolve())
    print(arguments.fixture.resolve())


if __name__ == "__main__":
    main()
