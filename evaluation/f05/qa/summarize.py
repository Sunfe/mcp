from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
from pathlib import Path
from statistics import mean
from typing import TypeAlias

from pydantic import JsonValue

from evaluation.f05.qa.record_run import fingerprints
from evaluation.f05.qa.support import EVIDENCE, ROOT, file_sha, save_json
from evaluation.database import snapshot_database

JsonObject: TypeAlias = dict[str, JsonValue]

def audit_report(report_path: Path, sources: dict[str, str]) -> JsonObject:
    report = json.loads(report_path.read_bytes())
    questions_path = report_path.parent / "demo" / "queries.jsonl"
    questions = [json.loads(line) for line in questions_path.read_text(encoding="utf-8").splitlines()]
    selected = {question["query_id"]: question for question in questions if question["split"] == report["options"]["split"]}
    assert report["query_set_sha256"] == file_sha(questions_path)
    assert report["database"]["corpus_id"] == report["database_end_sha256"]
    assert report["sources_sha256"] == sources
    preserved = report_path.parent / "demo" / "demo.db"
    frozen = report_path.parent / "verified-frozen-snapshot.db"
    with snapshot_database(preserved) as copied:
        assert file_sha(copied) == report["database"]["corpus_id"]
        if not frozen.exists():
            shutil.copyfile(copied, frozen)
    assert file_sha(frozen) == report["database"]["corpus_id"]
    modes = []
    for mode in report["modes"]:
        first = {}
        for trial in mode["requests"]:
            query_id = trial["sample"]["result"]["query_id"]
            if query_id not in first or trial["sample"]["submission_index"] < first[query_id]["sample"]["submission_index"]:
                first[query_id] = trial
        for label in ("quality", "candidate_quality"):
            metrics = []
            for query_id, question in selected.items():
                trial = first[query_id]
                result = trial["sample"]["result"]
                identities = result["ranked_chunk_ids"] if label == "quality" else trial["retrieval"]["metadata"]["candidate_ids"] if trial["retrieval"] else []
                cutoff = report["options"]["k"] if label == "quality" else report["options"]["candidates"]
                identities = list(dict.fromkeys(identities))[:cutoff]
                relevant = question["relevant_chunk_ids"]
                if question["answerable"]:
                    metrics.append((len(set(identities).intersection(relevant)) / len(relevant),
                                    next((1 / rank for rank, identity in enumerate(identities, 1) if identity in relevant), 0.)))
            summary = mode[label]["summary"]
            assert math.isclose(summary["recall_at_k"], mean(row[0] for row in metrics))
            assert math.isclose(summary["mrr_at_k"], mean(row[1] for row in metrics))
        performance = mode["performance"]
        success = sorted(trial["sample"]["latency_ms"] for trial in mode["requests"] if trial["sample"]["result"]["status"] == "ok")
        assert performance["successful_requests"] == len(success)
        assert performance["success_p95_ms"] == success[math.ceil(.95 * len(success)) - 1]
        assert math.isclose(performance["successful_queries_per_second"], len(success) / performance["elapsed_seconds"])
        for query_id, trial in first.items():
            assert mode["quality_submission_indices"][query_id] == trial["sample"]["submission_index"]
        modes.append({"requested": mode["requested_mode"], "complete": mode["requested_path_complete"],
                      "recall_at_k": mode["quality"]["summary"]["recall_at_k"],
                      "mrr_at_k": mode["quality"]["summary"]["mrr_at_k"],
                      "candidate_recall": mode["candidate_quality"]["summary"]["recall_at_k"],
                      "false_positive_rate": mode["quality"]["summary"]["false_positive_rate"],
                      "p95_ms": performance["success_p95_ms"], "degraded": performance["degraded_requests"]})
    return {"path": report_path.relative_to(ROOT).as_posix(), "split": report["options"]["split"],
            "corpus_id": report["database"]["corpus_id"], "query_sha256": report["query_set_sha256"], "modes": modes}


def main() -> None:
    current = fingerprints()
    previous_path = EVIDENCE / "candidate-2-final-evidence.json"
    previous = json.loads(previous_path.read_bytes())
    sources_json = json.dumps(current["sources"], sort_keys=True, separators=(",", ":")).encode()
    records = []
    first = None
    for path in sorted((EVIDENCE / "commands").glob("*.json")):
        record = json.loads(path.read_bytes())
        assert record["before"]["protected"] == record["after"]["protected"]
        assert record["before"]["sources"] == record["after"]["sources"]
        assert record["after"]["protected"] == current["protected"]
        if record["label"] == "candidate1-storage-ranking":
            first = record["before"]["sources"]
        if record["label"].startswith("candidate2"):
            assert record["before"]["sources"] == previous["sources_sha256"]
        if record["label"].startswith("candidate3"):
            assert record["before"]["sources"] == current["sources"]
        errors = path.with_suffix(".stderr.txt").read_text(encoding="utf-8")
        count = re.search(r"Ran (\d+) tests?", errors)
        records.append({"label": record["label"], "exit_code": record["exit_code"],
                        "seconds": record["seconds"], "reported_test_count": int(count.group(1)) if count else None})
    assert first is not None
    changed = sorted(path for path in set(first) | set(current["sources"])
                     if first.get(path) != current["sources"].get(path))
    changed_previous = sorted(path for path in set(previous["sources_sha256"]) | set(current["sources"])
                              if previous["sources_sha256"].get(path) != current["sources"].get(path))
    assert changed_previous == ["app/rag/index.py", "app/rag/provenance.py", "app/rag/schema.py"]
    reports = []
    historical_reports = []
    for candidate, manifest, destination in (("candidate-2", previous["sources_sha256"], historical_reports),
                                               ("candidate-3", current["sources"], reports)):
        for path in sorted((EVIDENCE / candidate).glob("evaluation-cli-*/dev.json")):
            if (path.parent / "demo" / "corpus-mismatch.db").exists():
                destination.extend(audit_report(report, manifest) for report in (path, path.with_name("holdout.json")))
    assert len(reports) == 2
    assert len(historical_reports) >= 2
    v1 = json.loads((EVIDENCE / "provenance-v1-fixture.json").read_bytes())
    assert file_sha(ROOT / v1["database"]) == v1["sha256"]
    qa_sources = {path.relative_to(ROOT).as_posix(): file_sha(path) for path in sorted((ROOT / "evaluation" / "f05" / "qa").rglob("*.py"))}
    summary = {"candidate": "F05-candidate-3", "sources_sha256": current["sources"],
               "source_manifest_sha256": hashlib.sha256(sources_json).hexdigest(),
               "candidate1_source_manifest_sha256": hashlib.sha256(json.dumps(first, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
               "candidate2_source_manifest_sha256": previous["source_manifest_sha256"],
               "candidate2_evidence_sha256": file_sha(previous_path),
               "source_files": len(current["sources"]), "changed_from_candidate1": changed,
               "changed_from_candidate2": changed_previous,
               "protected": current["protected"], "qa_sources_sha256": qa_sources,
               "recorded_commands": records, "audited_reports": reports,
               "historical_candidate2_audited_reports": historical_reports,
               "original_v1_fixture_sha256": v1["sha256"],
               "all_recorded_protected_hashes_unchanged": True,
               "all_each_command_source_hashes_unchanged": True}
    save_json(EVIDENCE / "candidate-3-final-evidence.json", summary)
    print(json.dumps({"candidate": summary["candidate"], "source_manifest_sha256": summary["source_manifest_sha256"],
        "candidate1_source_manifest_sha256": summary["candidate1_source_manifest_sha256"],
        "changed": changed, "commands": records, "audited_reports": reports,
        "protected_unchanged": True}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
