from __future__ import annotations

import hashlib
import json
import os
import queue
import socket
import sqlite3
import subprocess
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path

import httpx

from app.rag.models import Retrieval


class StartupIntegrationTests(unittest.TestCase):
    def test_start_restart_and_refresh_use_real_vectors_from_external_directories(self) -> None:
        project = Path(os.environ.get("STARTUP_PROJECT", Path(__file__).resolve().parents[1])).resolve()
        evidence = Path(tempfile.mkdtemp(prefix="startup-integration-", dir=project / "data"))
        print(f"Evidence: {evidence}", flush=True)
        protected = {path: hashlib.sha256(path.read_bytes()).hexdigest()
                     for path in (project / ".env", project / "knowledge.db") if path.is_file()}
        sources = (evidence / "资料 A", evidence / "external docs")
        for source in sources:
            source.mkdir()
        arm = sources[0] / "manual.txt"
        camera = sources[1] / "manual.txt"
        arm.write_text("机械臂使用逆运动学计算关节角度，舵机驱动连杆运动。", encoding="utf-8")
        camera.write_text("摄像头颜色识别使用LAB色彩空间和轮廓检测。", encoding="utf-8")
        selection = evidence / "directories.txt"
        selection.write_text("\n".join(str(path) for path in sources), encoding="utf-8")
        database = evidence / "knowledge.db"
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        environment = {
            **os.environ, "DB_PATH": str(database), "RAW_DIR": str(sources[0]),
            "RAW_DIRS_FILE": str(selection), "APP_HOST": "127.0.0.1", "APP_PORT": str(port),
            "API_TOKEN": "startup-smoke-local-token", "PYTHONUTF8": "1", "PIP_NO_INDEX": "1",
            "RAG_EMBEDDING_MANIFEST": "",
            "RAG_RERANKER_MANIFEST": "",
            "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
        }
        bash = os.environ.get("OMO_CODEX_GIT_BASH_PATH", "C:/Program Files/Git/bin/bash.exe")
        for attempt, arguments in enumerate((("rag",), ("rag",), (), ("reindex",))):
            events: queue.Queue[str] = queue.Queue()
            log = evidence / f"start-{attempt}.log"
            launch_environment = {**environment, "RAG_ENABLED": "0"}
            if attempt == 1 and os.environ.get("STARTUP_PROJECT"):
                launch_environment.pop("RAG_EMBEDDING_MANIFEST")
            if attempt >= 2:
                launch_environment.update(RAG_ENABLED="1", RAG_EMBEDDING_MANIFEST=str(evidence / "missing.json"))
            process = subprocess.Popen(
                [bash, str(project / "start.sh"), *arguments], cwd=evidence, env=launch_environment,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
            )

            def collect_output() -> None:
                if process.stdout is None:
                    events.put("missing_stdout")
                    return
                with log.open("w", encoding="utf-8") as stream:
                    for line in process.stdout:
                        stream.write(line)
                        stream.flush()
                        if "Application startup complete" in line:
                            events.put("ready")
                events.put("exited")

            reader = threading.Thread(target=collect_output, daemon=True)
            reader.start()
            try:
                self.assertEqual(events.get(timeout=180), "ready", log.read_text(encoding="utf-8"))
                if attempt == 0:
                    configuration = project / ".env"
                    protected[configuration] = hashlib.sha256(configuration.read_bytes()).hexdigest()
                with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=90,
                                  headers={"Authorization": "Bearer startup-smoke-local-token"}) as client:
                    if attempt >= 2:
                        with closing(sqlite3.connect(database)) as connection:
                            builds_before = connection.execute("SELECT COUNT(*) FROM rag_builds").fetchone()[0]
                        self.assertEqual(builds_before, 3)
                        arm.write_text(f"伺服电机关键词模式更新 {attempt}", encoding="utf-8")
                        client.post("/api/reindex", json={"full": False}).raise_for_status()
                        response = client.post("/api/retrieve", json={"query": "伺服电机", "mode": "hybrid"})
                        response.raise_for_status()
                        result = Retrieval.model_validate(response.json())
                        self.assertEqual(result.metadata.requested_mode, "hybrid")
                        self.assertEqual(result.metadata.effective_mode, "lexical")
                        self.assertIn("rag_disabled", result.metadata.reasons)
                        self.assertEqual([item.content for item in result.items], [arm.read_text(encoding="utf-8")])
                        with closing(sqlite3.connect(database)) as connection:
                            self.assertEqual(connection.execute("SELECT COUNT(*) FROM rag_builds").fetchone()[0], builds_before)
                        self.assertNotIn("[SETUP] Installing/checking RAG dependencies", log.read_text(encoding="utf-8"))
                        (evidence / f"keyword-{attempt}.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
                        continue
                    response = client.post("/api/retrieve", json={"query": "机械臂如何运动", "mode": "hybrid"})
                    response.raise_for_status()
                    result = Retrieval.model_validate(response.json())
                    self.assertEqual(result.metadata.reasons, ())
                    self.assertEqual(result.metadata.effective_mode, "hybrid")
                    self.assertEqual((result.metadata.total_chunks, result.metadata.covered_chunks), (2, 2))
                    self.assertEqual({item.source_path for item in result.items}, {str(arm), str(camera)})
                    (evidence / f"retrieval-{attempt}.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
                    with closing(sqlite3.connect(database)) as connection:
                        written = connection.execute("SELECT written FROM rag_builds ORDER BY id DESC LIMIT 1").fetchone()[0]
                    self.assertEqual(written, 2 if attempt == 0 else 0)
                    if attempt == 1:
                        arm.write_text("机械臂更新说明：伺服电机接收脉宽信号后驱动关节转动。", encoding="utf-8")
                        selection.write_text(str(sources[0]), encoding="utf-8")
                        refresh = client.post("/api/reindex", json={"full": False})
                        refresh.raise_for_status()
                        response = client.post("/api/retrieve", json={"query": "伺服电机", "mode": "vector"})
                        response.raise_for_status()
                        result = Retrieval.model_validate(response.json())
                        self.assertEqual(result.metadata.reasons, ())
                        self.assertEqual(result.metadata.effective_mode, "vector")
                        self.assertEqual((result.metadata.total_chunks, result.metadata.covered_chunks), (1, 1))
                        self.assertEqual([item.content for item in result.items], [arm.read_text(encoding="utf-8")])
                        self.assertTrue(camera.is_file())
                        (evidence / "retrieval-updated.json").write_text(result.model_dump_json(indent=2), encoding="utf-8")
            finally:
                subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                               capture_output=True, check=False, timeout=20)
                process.wait(timeout=20)
                reader.join(timeout=10)
                if process.stdout is not None:
                    process.stdout.close()
        invalid_environment = {**environment, "RAG_EMBEDDING_MANIFEST": str(evidence / "missing.json")}
        before = hashlib.sha256(database.read_bytes()).hexdigest()
        failed = subprocess.run([bash, str(project / "start.sh"), "rag"], cwd=evidence, env=invalid_environment,
                                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
        (evidence / "invalid-start.log").write_text(failed.stdout + failed.stderr, encoding="utf-8")
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("rag_embedding_manifest_missing", failed.stderr)
        self.assertEqual(hashlib.sha256(database.read_bytes()).hexdigest(), before)
        self.assertEqual({path: hashlib.sha256(path.read_bytes()).hexdigest() for path in protected}, protected)
        (evidence / "summary.json").write_text(json.dumps({
            "passed": True, "real_model": True, "starts": 4,
            "bundled_model": True,
            "manifest_configuration": ["blank", "unset" if os.environ.get("STARTUP_PROJECT") else "blank"],
            "keyword_modes": ["default", "reindex"], "keyword_refresh_builds_vectors": False,
            "initial_vectors": 2, "restart_vectors_written": 0,
            "updated_coverage": [1, 1], "invalid_config_exit": failed.returncode,
            "production_database_and_configuration_unchanged": True,
        }, indent=2), encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
