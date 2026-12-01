from __future__ import annotations

import hashlib
import importlib.metadata
import json
import math
import re
from pathlib import Path

from app.rag.models import load_spec
from evaluation.f05.qa.continuation_record import EVIDENCE, snapshot
from evaluation.f05.qa.real_model_probe import verify_manifest_files
from evaluation.f05.qa.support import ROOT, file_sha, save_json


def main() -> None:
    target = EVIDENCE / "continuation-final-evidence.json"
    if target.exists():
        raise FileExistsError(target)
    current = snapshot()
    local = ROOT / "data/f05-local"
    freeze_path = local / "chat2-current-freeze-20261130.json"
    freeze = json.loads(freeze_path.read_bytes())
    assert current["sources"] == freeze["sources"]
    source_sha = hashlib.sha256(json.dumps(current["sources"], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert source_sha == freeze["sources_manifest_sha256"]
    for name, record in freeze["artifacts"].items():
        path = ROOT / name
        assert (path.stat().st_size, file_sha(path)) == (record["bytes"], record["sha256"]), name
    records = []
    for path in sorted((EVIDENCE / "commands").glob("*.json")):
        record = json.loads(path.read_bytes())
        assert record["before"]["sources"] == record["after"]["sources"], path
        assert record["before"]["protected"] == record["after"]["protected"] == current["protected"], path
        if record["label"].startswith(("real-", "current-dependency", "current-f00", "build-sources-green")):
            assert record["after"]["sources"] == current["sources"], path
            assert record["exit_code"] == 0, path
        errors = path.with_suffix(".stderr.txt").read_text(encoding="utf-8")
        count = re.search(r"Ran (\d+) tests?", errors)
        records.append({"label": record["label"], "sha256": file_sha(path),
                        "exit_code": record["exit_code"], "seconds": record["seconds"],
                        "reported_test_count": int(count.group(1)) if count else None})
    models = {}
    for kind in ("embedding", "reranker"):
        manifest = local / f"{kind}-real-20261130.json"
        spec = load_spec(manifest)
        verify_manifest_files(spec)
        models[kind] = {"manifest": str(manifest), "manifest_sha256": file_sha(manifest),
                        "model_key": spec.key, "spec": spec.model_dump(mode="json")}
    assets_path = local / "model-acquisition-assets-20261130.json"
    assets = json.loads(assets_path.read_text(encoding="utf-8-sig"))
    acquired = {(asset["model"], asset["path"]): asset for asset in assets}
    expected_assets = {(kind, entry["path"]): entry for kind, model in models.items() for entry in model["spec"]["files"]}
    assert set(acquired) == set(expected_assets)
    for identity, expected in expected_assets.items():
        asset = acquired[identity]
        assert (asset["bytes"], asset["sha256"]) == (expected["bytes"], expected["sha256"])
        if asset["git_blob_sha1"] is not None:
            content = (Path(models[identity[0]]["spec"]["directory"]) / identity[1]).read_bytes()
            assert hashlib.sha1(b"blob " + str(len(content)).encode() + b"\0" + content).hexdigest() == asset["git_blob_sha1"]
    inventory_path = local / "dependency-inventory-20261130.json"
    inventory = json.loads(inventory_path.read_bytes())
    expected_versions = {re.sub(r"[-_.]+", "-", item["name"]).lower(): item["version"] for item in inventory["distributions"]}
    actual_versions = {re.sub(r"[-_.]+", "-", item.metadata["Name"]).lower(): item.version for item in importlib.metadata.distributions()}
    assert actual_versions == expected_versions
    dependency_files = 0
    for installed in inventory["distributions"]:
        distribution = importlib.metadata.distribution(installed["name"])
        for record in installed["files"]:
            path = Path(distribution.locate_file(record["path"]))
            assert (path.stat().st_size, file_sha(path)) == (record["bytes"], record["sha256"]), str(path)
            dependency_files += 1
    fixture = EVIDENCE / "real-fixture-v1"
    probe = json.loads((EVIDENCE / "real-model-probe-v1.json").read_bytes())
    assert probe["passed"] is True and not probe["children_after_close"]
    audit = json.loads((EVIDENCE / "real-eval-independent-audit-v1.json").read_bytes())
    assert audit["all_requested_paths_complete"] is True
    reports = [json.loads((fixture / f"{split}.json").read_bytes()) for split in ("dev", "holdout")]
    for report in reports:
        for mode in report["modes"]:
            for query_id in mode["quality_submission_indices"]:
                repeated = [trial["sample"]["result"]["ranked_chunk_ids"] for trial in mode["requests"]
                            if trial["sample"]["result"]["query_id"] == query_id]
                assert repeated and all(ranking == repeated[0] for ranking in repeated)
    surface = json.loads((EVIDENCE / "real-surface-v1/real-surface-evidence.json").read_bytes())
    assert surface["passed"] is True
    assert surface["database_before"] == surface["database_after"] == file_sha(fixture / "frozen.db")
    restarted_rankings = []
    for response in surface["cold_http"]:
        mode = next(mode for mode in reports[0]["modes"] if mode["requested_mode"] == response["mode"])
        baseline = next(trial["retrieval"] for trial in mode["requests"] if trial["sample"]["result"]["query_id"] == "qa-dev-02")
        body = response["body"]
        assert body["query"] == baseline["query"]
        assert [item["chunk_id"] for item in body["items"]] == [item["chunk_id"] for item in baseline["items"]]
        score_field = "vector_score" if response["mode"] == "vector" else "rerank_score"
        differences = [abs(actual[score_field] - previous[score_field]) for actual, previous in zip(body["items"], baseline["items"], strict=True)]
        assert all(math.isclose(actual[score_field], previous[score_field], rel_tol=1e-5, abs_tol=1e-5)
                   for actual, previous in zip(body["items"], baseline["items"], strict=True))
        restarted_rankings.append({"mode": response["mode"], "query": body["query"],
                                   "chunk_ids": [item["chunk_id"] for item in body["items"]],
                                   "maximum_score_difference": max(differences)})
    license_path = local / "FlagEmbedding-MIT-LICENSE"
    assert license_path.stat().st_size == 1065
    assert file_sha(license_path) == "587a673933425dbc36ec61268d3b954051b2d3ef3c9b322ede357976055ffdd5"
    after = snapshot()
    assert current == after
    evidence = {"source_manifest_sha256": source_sha, "sources_sha256": current["sources"],
                "qa_sources_sha256": current["qa_sources"], "protected": current["protected"],
                "parent_freeze_sha256": file_sha(freeze_path), "models": models,
                "asset_count": len(assets), "asset_inventory_sha256": file_sha(assets_path),
                "dependency_inventory_sha256": file_sha(inventory_path), "dependency_distributions": len(expected_versions),
                "dependency_files_verified": dependency_files, "license_companion_sha256": file_sha(license_path),
                "corpus_id": file_sha(fixture / "frozen.db"), "query_sha256": file_sha(fixture / "queries.jsonl"),
                "cross_process_restarted_rankings": restarted_rankings, "records": records,
                "all_command_protected_and_source_snapshots_unchanged": True,
                "all_current_formal_repeated_rankings_stable": True, "passed": True}
    save_json(target, evidence)
    print(json.dumps({key: evidence[key] for key in ("source_manifest_sha256", "asset_count", "dependency_distributions",
                                                    "dependency_files_verified", "corpus_id", "query_sha256", "cross_process_restarted_rankings", "passed")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
