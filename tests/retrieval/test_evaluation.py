from __future__ import annotations

import hashlib
import json
import math
import shutil
import sqlite3
import threading
import unittest
from contextlib import closing
from unittest.mock import patch

from app.rag.models import RagError
from app.rag.retrieve import retrieve
from evaluation.database import snapshot_database
from evaluation.retrieval.prepare_demo import prepare
from evaluation.retrieval.runner import Options, ablation, run_mode
from evaluation.models import EvaluationError, load_queries, load_rankings
from tests.retrieval.support import ROOT, case_directory, file_sha, run_python, save_json


class EvaluationTests(unittest.TestCase):
    def test_actual_cli_dev_holdout_numbers_source_bindings_and_complete_query_bytes(self) -> None:
        directory = case_directory("evaluation-cli")
        demo = directory / "demo"
        prepared = run_python("-m", "evaluation.retrieval.prepare_demo", "--output-directory", str(demo))
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        database, questions = demo / "demo.db", demo / "queries.jsonl"
        before = file_sha(database)
        dataset = load_queries(questions)
        reports = {}
        for split, count in (("dev", 6), ("holdout", 1)):
            output = directory / f"{split}.json"
            completed = run_python("-m", "evaluation.retrieval", "--database", str(database), "--queries", str(questions),
                "--split", split, "--k", "3", "--repeats", "2", "--warmup", "1", "--concurrency", "2", "--output", str(output))
            self.assertEqual(completed.returncode, 0, completed.stderr)
            report = json.loads(output.read_bytes())
            reports[split] = report
            self.assertEqual(report["database"]["corpus_id"], report["database_end_sha256"])
            self.assertEqual(report["query_set_sha256"], hashlib.sha256(questions.read_bytes()).hexdigest())
            expected_sources = {path.relative_to(ROOT).as_posix(): file_sha(path)
                for source in (ROOT / "app", ROOT / "evaluation") for path in source.rglob("*.py") if "qa" not in path.parts}
            self.assertEqual(report["sources_sha256"], expected_sources)
            self.assertEqual(len(report["modes"]), 4)
            for mode in report["modes"]:
                performance = mode["performance"]
                requests = mode["requests"]
                self.assertEqual((len(requests), len(mode["warmup"])), (count * 2, 1))
                successful = sorted(trial["sample"]["latency_ms"] for trial in requests if trial["sample"]["result"]["status"] == "ok")
                self.assertEqual((performance["successful_requests"], performance["error_requests"]), (len(successful), count * 2 - len(successful)))
                self.assertEqual(performance["success_p95_ms"], successful[math.ceil(.95 * len(successful)) - 1])
                self.assertAlmostEqual(performance["successful_queries_per_second"], len(successful) / performance["elapsed_seconds"])
                first = {trial["sample"]["result"]["query_id"]: trial for trial in requests[:count]}
                recalls, reciprocal = [], []
                for question in dataset.selected(split):
                    trial = first[question.query_id]
                    self.assertEqual(mode["quality_submission_indices"][question.query_id], trial["sample"]["submission_index"])
                    identities = list(dict.fromkeys(trial["sample"]["result"]["ranked_chunk_ids"]))[:3]
                    if question.answerable:
                        recalls.append(len(set(identities).intersection(question.relevant_chunk_ids)) / len(question.relevant_chunk_ids))
                        reciprocal.append(next((1 / rank for rank, identity in enumerate(identities, 1) if identity in question.relevant_chunk_ids), 0.))
                self.assertAlmostEqual(mode["quality"]["summary"]["recall_at_k"], sum(recalls) / len(recalls))
                self.assertAlmostEqual(mode["quality"]["summary"]["mrr_at_k"], sum(reciprocal) / len(reciprocal))
                self.assertEqual(mode["requested_path_complete"], mode["requested_mode"] == "lexical")
                self.assertIsNone(performance["model_child_rss_bytes"])
                self.assertEqual(performance["model_child_rss_reason"], "not_sampled")
        self.assertEqual(file_sha(database), before)
        self.assertEqual(reports["dev"]["database"]["corpus_id"], reports["holdout"]["database"]["corpus_id"])
        changed = directory / "questions-changed.jsonl"
        lines = questions.read_text(encoding="utf-8").splitlines()
        held = json.loads(lines[-1])
        held["query"] = "altered unselected holdout wording"
        lines[-1] = json.dumps(held)
        changed.write_text("\n".join(lines) + "\n", encoding="utf-8")
        altered = load_queries(changed)
        self.assertNotEqual(altered.sha256, dataset.sha256)
        rankings = directory / "old-rankings.jsonl"
        rankings.write_text("\n".join(json.dumps(row) for row in reports["dev"]["modes"][0]["first_results"]) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(EvaluationError, "ranking_identity_mismatch"):
            load_rankings(rankings, altered, "dev")
        changed_database = demo / "corpus-mismatch.db"
        shutil.copyfile(database, changed_database)
        with closing(sqlite3.connect(changed_database)) as conn, conn:
            conn.execute("UPDATE chunks SET content='changed corpus' WHERE id=1")
        with self.assertRaisesRegex(EvaluationError, "benchmark_corpus_mismatch"):
            ablation(changed_database, dataset, Options(k=3, repeats=1, warmup=0))
        self.assertEqual(file_sha(database), before)

    def test_runtime_concurrency_preserves_first_error_and_separates_warmup(self) -> None:
        directory = case_directory("r2-concurrency")
        prepare(directory / "demo")
        dataset = load_queries(directory / "demo" / "queries.jsonl")
        calls: dict[str, int] = {}
        completions: list[tuple[str, int]] = []
        lock = threading.Lock()
        later_completed = threading.Event()
        first_query = dataset.selected("dev")[0].query

        def delayed_first_error(path, request, **kwargs):
            with lock:
                calls[request.query] = calls.get(request.query, 0) + 1
                number = calls[request.query]
            if request.query == first_query and number == 2:
                if not later_completed.wait(timeout=15):
                    raise RagError("retrieval_later_repeat_did_not_complete")
                with lock:
                    completions.append((request.query, number))
                raise RagError("retrieval_first_formal_error")
            result = retrieve(path, request, **kwargs)
            with lock:
                completions.append((request.query, number))
            if request.query == first_query and number == 3:
                later_completed.set()
            return result

        with snapshot_database(directory / "demo" / "demo.db") as snapshot, patch("evaluation.retrieval.runner.retrieve", delayed_first_error):
            report = run_mode(snapshot, dataset, "lexical", Options(k=3, repeats=3, warmup=1, concurrency=4), None, None)
        self.assertEqual(report.warmup[0].sample.result.status, "ok")
        first = next(row for row in report.first_results if row.query_id == dataset.selected("dev")[0].query_id)
        self.assertEqual((first.status, first.error_kind), ("error", "RagError"))
        self.assertEqual(report.quality.summary.error_count, 1)
        self.assertEqual((report.performance.successful_requests, report.performance.error_requests), (17, 1))
        self.assertEqual(report.quality_submission_indices[first.query_id], 0)
        self.assertLess(completions.index((first_query, 3)), completions.index((first_query, 2)))
        save_json(directory / "runtime-first-error.json", {"completion_order": completions, "report": report.model_dump()})
