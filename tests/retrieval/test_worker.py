from __future__ import annotations

import json
import multiprocessing
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from app.rag.assets import inventory, verify_assets
from app.rag.inference import LocalModel
from app.rag.models import RagError
from tests.retrieval.fault_worker import synthetic_worker
from tests.retrieval.support import case_directory, oracle_spec, save_json


class WorkerTests(unittest.TestCase):
    def test_real_supervisor_reaps_request_timeout_rejects_busy_and_restarts(self) -> None:
        directory = case_directory("worker-timeout")
        (directory / "tokenizer_config.json").write_text('{"model_max_length":512}', encoding="utf-8")
        (directory / "retrieval-fixture.bin").write_bytes(b"synthetic supervision fixture; no model")
        spec = oracle_spec(directory=str(directory), revision="retrieval-request-timeout")
        spec = spec.model_copy(update={"files": inventory(directory)})
        model = LocalModel(spec, startup_seconds=5, request_seconds=.6)
        marker = directory / "retrieval-worker-marker.json"
        before = {process.pid for process in multiprocessing.active_children()}
        started = time.monotonic()
        try:
            with patch("app.rag.inference.worker", synthetic_worker), ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(model.embed, ("first",))
                deadline = time.monotonic() + 8
                while not marker.exists() and not future.done() and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertTrue(marker.exists())
                with self.assertRaisesRegex(RagError, "model_busy"):
                    model.embed(("busy",))
                with self.assertRaisesRegex(RagError, "model_timeout"):
                    future.result(timeout=8)
                elapsed = time.monotonic() - started
                old_pid = json.loads(marker.read_bytes())["pid"]
                self.assertNotIn(old_pid, {process.pid for process in multiprocessing.active_children()})
                marker.unlink()
                (directory / "retrieval-worker-marker.json").write_text(json.dumps({"pid": old_pid}), encoding="utf-8")
                updated = spec.model_copy(update={"files": inventory(directory)})
                model.spec = updated
                self.assertEqual(model.embed(("after timeout",)), ((1., 0.),))
                self.assertNotEqual(model._process.pid, old_pid)
                save_json(directory / "supervision-evidence.json", {"first_pid": old_pid,
                          "second_pid": model._process.pid, "elapsed_seconds": elapsed,
                          "synthetic_worker": True, "real_model_executed": False})
        finally:
            model.close()
        self.assertEqual({process.pid for process in multiprocessing.active_children()}, before)

    def test_real_supervisor_reaps_cold_start_timeout_and_missing_package_failure(self) -> None:
        directory = case_directory("worker-cold")
        (directory / "tokenizer_config.json").write_text('{"model_max_length":512}', encoding="utf-8")
        spec = oracle_spec(directory=str(directory), revision="retrieval-startup-timeout")
        spec = spec.model_copy(update={"files": inventory(directory)})
        before = {process.pid for process in multiprocessing.active_children()}
        model = LocalModel(spec, startup_seconds=.6, request_seconds=.2)
        try:
            with patch("app.rag.inference.worker", synthetic_worker), self.assertRaisesRegex(RagError, "model_timeout"):
                model.embed(("startup",))
        finally:
            model.close()
        self.assertEqual({process.pid for process in multiprocessing.active_children()}, before)
        marker = directory / "retrieval-worker-marker.json"
        if marker.exists():
            marker.unlink()
        actual = LocalModel(spec, startup_seconds=5)
        try:
            with self.assertRaisesRegex(RagError, "local_model_failed"):
                actual.embed(("missing package",))
        finally:
            actual.close()
        self.assertEqual({process.pid for process in multiprocessing.active_children()}, before)

    def test_asset_inventory_and_token_policy_fail_closed(self) -> None:
        directory = case_directory("asset-policy")
        config = directory / "tokenizer_config.json"
        config.write_text('{"model_max_length":512}', encoding="utf-8")
        spec = oracle_spec(directory=str(directory))
        spec = spec.model_copy(update={"files": inventory(directory)})
        verify_assets(spec)
        self.assertEqual(spec.key, spec.model_copy(update={"directory": "different-location"}).key)
        config.write_text('{"model_max_length":256}', encoding="utf-8")
        with self.assertRaisesRegex(RagError, "model_files_mismatch"):
            verify_assets(spec)
        changed = spec.model_copy(update={"files": inventory(directory)})
        with self.assertRaisesRegex(RagError, "model_token_policy_mismatch"):
            verify_assets(changed)
        config.write_text('{"model_max_length":512,"truncation_side":"left"}', encoding="utf-8")
        changed = spec.model_copy(update={"files": inventory(directory)})
        with self.assertRaisesRegex(RagError, "model_token_policy_mismatch"):
            verify_assets(changed)
