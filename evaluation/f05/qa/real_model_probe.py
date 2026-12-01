from __future__ import annotations

import argparse
import math
import multiprocessing
from pathlib import Path
from time import perf_counter

from app.rag.inference import LocalModel
from app.rag.models import ModelSpec, load_spec
from evaluation.f05.qa.real_fixture import DOCUMENTS
from evaluation.f05.qa.support import file_sha, save_json


def verify_manifest_files(spec: ModelSpec) -> None:
    directory = Path(spec.directory).resolve()
    actual = {path.relative_to(directory).as_posix(): (path.stat().st_size, file_sha(path))
              for path in directory.rglob("*") if path.is_file()}
    expected = {item.path: (item.bytes, item.sha256) for item in spec.files}
    if not expected or actual != expected:
        raise AssertionError("independent complete asset inventory does not match model manifest")


def probe(embedding_manifest: Path, reranker_manifest: Path, output: Path) -> None:
    embedding_spec = load_spec(embedding_manifest)
    reranker_spec = load_spec(reranker_manifest)
    if (embedding_spec.kind, reranker_spec.kind) != ("embedding", "reranker"):
        raise AssertionError("real probe requires both actual model kinds")
    verify_manifest_files(embedding_spec)
    verify_manifest_files(reranker_spec)
    embedding = LocalModel(embedding_spec)
    reranker = LocalModel(reranker_spec)
    relevant = next(document.text for document in DOCUMENTS if document.key == "fan")
    unrelated = next(document.text for document in DOCUMENTS if document.key == "travel")
    query = "机柜散热风扇停转导致过热保护，应如何排查"
    before_children = {child.pid for child in multiprocessing.active_children()}
    evidence = {"embedding_manifest_sha256": file_sha(embedding_manifest),
                "reranker_manifest_sha256": file_sha(reranker_manifest),
                "embedding": embedding_spec.model_dump(), "reranker": reranker_spec.model_dump(),
                "fixture_origin": "synthetic", "inference": "actual LocalModel with supplied assets",
                "passed": False}
    try:
        started = perf_counter()
        vectors = embedding.embed((relevant, unrelated))
        evidence["embedding_first_call_seconds"] = perf_counter() - started
        if len(vectors) != 2 or any(len(vector) != embedding_spec.dimension for vector in vectors):
            raise AssertionError("actual document embedding shape differs from manifest")
        if any(not math.isfinite(value) for vector in vectors for value in vector):
            raise AssertionError("actual document embedding contains a nonfinite value")
        if vectors[0] == vectors[1] or any(sum(value * value for value in vector) == 0 for vector in vectors):
            raise AssertionError("actual embeddings are zero or constant across different inputs")
        first_query = embedding.embed((query,), query=True)[0]
        if len(first_query) != embedding_spec.dimension or any(not math.isfinite(value) for value in first_query):
            raise AssertionError("actual query embedding differs from the model dimension or contains nonfinite values")
        old_embedding_children = {child.pid for child in multiprocessing.active_children()} - before_children
        evidence["document_vectors"] = vectors
        evidence["query_vector_before_restart"] = first_query
        evidence["embedding_child_pids_before_restart"] = sorted(old_embedding_children)
        embedding.close()
        if old_embedding_children.intersection(child.pid for child in multiprocessing.active_children()):
            raise AssertionError("actual embedding worker survived close")
        second_query = embedding.embed((query,), query=True)[0]
        if len(first_query) != len(second_query) or any(not math.isclose(first, second, rel_tol=1e-5, abs_tol=1e-6)
                                                      for first, second in zip(first_query, second_query, strict=True)):
            raise AssertionError("actual query embedding changed after worker restart")
        evidence["query_vector_after_restart"] = second_query
        evidence["embedding_child_pids_after_restart"] = sorted({child.pid for child in multiprocessing.active_children()} - before_children)
        started = perf_counter()
        forward = reranker.rerank(query, (unrelated, relevant))
        evidence["reranker_first_call_seconds"] = perf_counter() - started
        reverse = reranker.rerank(query, (relevant, unrelated))
        evidence["rerank_query"] = query
        evidence["rerank_input_order"] = ["travel", "fan"]
        evidence["rerank_scores"] = forward
        evidence["rerank_reversed_scores"] = reverse
        if len(forward) != 2 or len(reverse) != 2 or any(not math.isfinite(score) for score in (*forward, *reverse)):
            raise AssertionError("actual Chinese reranker scores are invalid")
        if not forward[1] > forward[0]:
            raise AssertionError("actual Chinese reranker did not prefer the explicit relevant passage to the unrelated control")
        if any(not math.isclose(first, second, rel_tol=1e-5, abs_tol=1e-5)
               for first, second in zip(forward, reversed(reverse), strict=True)):
            raise AssertionError("actual reranker scores are not aligned to passage input order")
        evidence["checks_complete"] = True
    finally:
        embedding.close()
        reranker.close()
        evidence["children_after_close"] = sorted({child.pid for child in multiprocessing.active_children()} - before_children)
        evidence["passed"] = evidence.get("checks_complete") is True and not evidence["children_after_close"]
        output.parent.mkdir(parents=True, exist_ok=True)
        save_json(output, evidence)
    if evidence["children_after_close"]:
        raise AssertionError("actual model processes remain after close")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--embedding-manifest", required=True, type=Path)
    parser.add_argument("--reranker-manifest", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    arguments = parser.parse_args()
    if arguments.output.exists():
        raise FileExistsError(arguments.output)
    probe(arguments.embedding_manifest, arguments.reranker_manifest, arguments.output)
    print(arguments.output)


if __name__ == "__main__":
    main()
