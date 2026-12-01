from __future__ import annotations

import argparse
import hashlib
import json
import math
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path
from typing import TypedDict

from app.rag.models import load_spec
from evaluation.f05.qa.continuation_record import environment_versions, snapshot
from evaluation.f05.qa.support import file_sha, save_json


class ReportAudit(TypedDict):
    path: str
    report_sha256: str
    split: str
    query_sha256: str
    corpus_id: str
    modes: list[dict]


def compare_summary(actual: dict, rows: list[dict]) -> None:
    answerable = [row for row in rows if row["answerable"]]
    absent = [row for row in rows if row["answerable"] is False]
    expected = {
        "query_count": len(rows), "answerable_count": len(answerable), "no_answer_count": len(absent),
        "unjudged_count": 0, "partial_label_count": 0,
        "error_count": sum(row["status"] == "error" for row in rows),
        "recall_at_k": sum(row["recall_at_k"] for row in answerable) / len(answerable) if answerable else None,
        "mrr_at_k": sum(row["mrr_at_k"] for row in answerable) / len(answerable) if answerable else None,
        "empty_result_rate": sum(row["status"] == "ok" and row["returned_count"] == 0 for row in absent) / len(absent) if absent else None,
        "false_positive_rate": sum(row["status"] == "ok" and row["returned_count"] > 0 for row in absent) / len(absent) if absent else None,
        "no_answer_error_rate": sum(row["status"] == "error" for row in absent) / len(absent) if absent else None,
        "quality_null_reason": None if answerable else "no_eligible_queries",
        "no_answer_null_reason": None if absent else "no_eligible_queries",
    }
    assert set(actual) == set(expected), (actual, expected)
    for key, value in expected.items():
        assert math.isclose(actual[key], value, rel_tol=1e-12, abs_tol=1e-12) if isinstance(value, float) else actual[key] == value, (key, actual[key], value)


def audit_score(score: dict, questions: dict[str, dict], first: dict[str, dict], cutoff: int, *, candidates: bool) -> None:
    expected_rows = []
    for query_id, question in questions.items():
        trial = first[query_id]
        result = trial["sample"]["result"]
        if candidates:
            identities = trial["retrieval"]["metadata"]["candidate_ids"] if trial["retrieval"] else []
        else:
            identities = result["ranked_chunk_ids"]
        identities = list(dict.fromkeys(identities))[:cutoff]
        relevant = set(question["relevant_chunk_ids"])
        hits = relevant.intersection(identities)
        expected_rows.append({
            "query_id": query_id, "category": question["category"], "origin": question["origin"],
            "split": question["split"], "label_status": question["label_status"], "status": result["status"],
            "answerable": question["answerable"], "relevant_count": len(relevant), "hit_count": len(hits),
            "recall_at_k": len(hits) / len(relevant) if relevant else None,
            "mrr_at_k": next((1 / position for position, identity in enumerate(identities, 1) if identity in relevant), 0.) if relevant else None,
            "returned_count": len(identities),
        })
    assert score["k"] == cutoff
    assert {row["query_id"]: row for row in score["per_query"]} == {row["query_id"]: row for row in expected_rows}
    compare_summary(score["summary"], expected_rows)
    groups = {(group["dimension"], group["value"]): group["summary"] for group in score["groups"]}
    expected_groups = set()
    for dimension in ("category", "origin", "split", "label_status"):
        values = {question[dimension] for question in questions.values()}
        if dimension == "category":
            values.update(("parameter", "chinese", "table", "similar_model", "no_answer"))
        for value in values:
            expected_groups.add((dimension, value))
            compare_summary(groups[dimension, value], [row for row in expected_rows if row[dimension] == value])
    assert set(groups) == expected_groups


def audit_report(path: Path, fixture: Path, embedding_manifest: Path, reranker_manifest: Path) -> ReportAudit:
    report = json.loads(path.read_bytes())
    question_file = fixture / "queries.jsonl"
    all_questions = [json.loads(line) for line in question_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    options = report["options"]
    questions = {question["query_id"]: question for question in sorted(all_questions, key=lambda row: row["query_id"])
                 if question["split"] == options["split"]}
    assert len(questions) == (5 if options["split"] == "dev" else 3)
    assert all(question["origin"] == "synthetic" and question["label_status"] == "complete" for question in all_questions)
    corpus = file_sha(fixture / "frozen.db")
    query_sha = file_sha(question_file)
    assert report["query_set_sha256"] == query_sha
    assert {question["corpus_id"] for question in all_questions} == {corpus}
    assert report["database"]["corpus_id"] == report["database_end_sha256"] == corpus
    assert report["sources_sha256"] == snapshot()["sources"]
    versions = environment_versions()
    assert report["dependencies"] == {name: versions[name] for name in ("fastembed", "onnxruntime", "numpy")}
    embedding, reranker = load_spec(embedding_manifest), load_spec(reranker_manifest)
    assert report["embedding"] == embedding.model_dump(mode="json")
    assert report["reranker"] == reranker.model_dump(mode="json")
    with closing(sqlite3.connect(fixture / "frozen.db")) as connection:
        originals = {row[0]: row[1:] for row in connection.execute(
            "SELECT c.id,c.document_id,c.content,d.path FROM chunks c JOIN documents d ON c.document_id=d.id")}
        assert connection.execute("SELECT active_model_key FROM rag_state").fetchone()[0] == embedding.key
    assert len(originals) == 8
    assert [mode["requested_mode"] for mode in report["modes"]] == ["lexical", "vector", "hybrid", "rerank"]
    modes = []
    for mode in report["modes"]:
        requested = mode["requested_mode"]
        requests = mode["requests"]
        assert len(requests) == len(questions) * options["repeats"]
        assert {trial["sample"]["submission_index"] for trial in requests} == set(range(len(requests)))
        assert len(mode["warmup"]) == options["warmup"]
        first = {}
        degraded = []
        for trial in sorted(requests, key=lambda row: row["sample"]["submission_index"]):
            sample, retrieval = trial["sample"], trial["retrieval"]
            result = sample["result"]
            query_id = result["query_id"]
            assert query_id == list(questions)[sample["submission_index"] % len(questions)]
            assert sample["repeat_index"] == sample["submission_index"] // len(questions)
            assert result["corpus_id"] == corpus and result["query_set_sha256"] == query_sha
            assert math.isfinite(sample["latency_ms"]) and sample["latency_ms"] >= 0
            first.setdefault(query_id, trial)
            if retrieval is None:
                assert result["status"] == "error" and not result["ranked_chunk_ids"]
                continue
            metadata = retrieval["metadata"]
            assert retrieval["query"] == questions[query_id]["query"] and metadata["requested_mode"] == requested
            assert result["ranked_chunk_ids"] == [item["chunk_id"] for item in retrieval["items"]]
            assert set(metadata["candidate_ids"]).issubset(originals)
            if metadata["effective_mode"] != requested or metadata["reasons"]:
                degraded.append(trial)
            else:
                if requested != "lexical":
                    assert metadata["model_key"] == embedding.key and metadata["covered_chunks"] == metadata["total_chunks"] == len(originals)
                if requested == "rerank":
                    assert metadata["reranker_key"] == reranker.key
                score_field = {"lexical": "lexical_score", "vector": "vector_score", "hybrid": "fusion_score", "rerank": "rerank_score"}[requested]
                assert all(item[score_field] is not None and math.isfinite(item[score_field]) for item in retrieval["items"])
            for item in retrieval["items"]:
                document_id, content, source_path = originals[item["chunk_id"]]
                assert (item["document_id"], item["content"], item["source_path"]) == (document_id, content, source_path)
                assert item["content_sha256"] == hashlib.sha256(content.encode("utf-8")).hexdigest()
        assert mode["quality_submission_indices"] == {query_id: trial["sample"]["submission_index"] for query_id, trial in first.items()}
        assert {result["query_id"]: result for result in mode["first_results"]} == {query_id: trial["sample"]["result"] for query_id, trial in first.items()}
        audit_score(mode["quality"], questions, first, options["k"], candidates=False)
        audit_score(mode["candidate_quality"], questions, first, options["candidates"], candidates=True)
        successful = sorted(trial["sample"]["latency_ms"] for trial in requests if trial["sample"]["result"]["status"] == "ok")
        performance = mode["performance"]
        assert performance["successful_requests"] == len(successful) and performance["error_requests"] == len(requests) - len(successful)
        assert performance["success_p95_ms"] == (successful[math.ceil(.95 * len(successful)) - 1] if successful else None)
        assert math.isclose(performance["successful_queries_per_second"], len(successful) / performance["elapsed_seconds"])
        assert performance["degraded_requests"] == len(degraded) and performance["degraded_rate"] == len(degraded) / len(requests)
        assert performance["degradation_reasons"] == dict(Counter(reason for trial in degraded for reason in trial["retrieval"]["metadata"]["reasons"]))
        complete = not degraded and len(successful) == len(requests)
        assert mode["requested_path_complete"] == complete
        modes.append({"requested_mode": requested, "complete": complete,
                      "quality": mode["quality"]["summary"], "candidate_quality": mode["candidate_quality"]["summary"],
                      "performance": performance, "quality_submission_indices": mode["quality_submission_indices"]})
    return {"path": str(path), "report_sha256": file_sha(path), "split": options["split"],
            "query_sha256": query_sha, "corpus_id": corpus, "modes": modes}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", required=True, type=Path)
    parser.add_argument("--embedding-manifest", required=True, type=Path)
    parser.add_argument("--reranker-manifest", required=True, type=Path)
    parser.add_argument("--reports", required=True, type=Path, nargs=2)
    parser.add_argument("--output", required=True, type=Path)
    arguments = parser.parse_args()
    if arguments.output.exists():
        raise FileExistsError(arguments.output)
    reports = [audit_report(path, arguments.fixture, arguments.embedding_manifest, arguments.reranker_manifest)
               for path in arguments.reports]
    assert {report["split"] for report in reports} == {"dev", "holdout"}
    complete = all(mode["complete"] for report in reports for mode in report["modes"])
    save_json(arguments.output, {"reports": reports, "all_requested_paths_complete": complete})
    if not complete:
        raise AssertionError("actual four-mode evaluation contains errors or degraded requested paths; preserved audit and reports")
    print(arguments.output)


if __name__ == "__main__":
    main()
