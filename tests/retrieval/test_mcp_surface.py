from __future__ import annotations

import json
import os
import queue
import socket
import subprocess
import threading
import time
import unittest
from pathlib import Path
from typing import TypeAlias

import httpx
from pydantic import JsonValue

from tests.retrieval.support import ROOT, case_directory, create_database, file_sha, python_command, save_json

JsonObject: TypeAlias = dict[str, JsonValue]

class StdioClient:
    def __init__(self, environment: dict[str, str], directory: Path) -> None:
        self.errors = (directory / "mcp.stderr.txt").open("w", encoding="utf-8")
        self.process = subprocess.Popen(python_command("-m", "app.mcp_server"), cwd=ROOT, env=environment,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.errors,
            text=True, encoding="utf-8", bufsize=1)
        self.messages: queue.Queue[str] = queue.Queue()
        self.transcript: list[dict] = []
        self.counter = 0

        def read_lines() -> None:
            for line in self.process.stdout:
                self.messages.put(line)

        self.reader = threading.Thread(target=read_lines, daemon=True)
        self.reader.start()

    def send(self, message: dict) -> None:
        self.transcript.append({"direction": "client", "message": message})
        self.process.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
        self.process.stdin.flush()

    def request(self, method: str, parameters: JsonObject) -> JsonObject:
        self.counter += 1
        self.send({"jsonrpc": "2.0", "id": self.counter, "method": method, "params": parameters})
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            line = self.messages.get(timeout=max(.01, deadline - time.monotonic()))
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                self.transcript.append({"direction": "server-non-json", "text": line})
                continue
            self.transcript.append({"direction": "server", "message": message})
            if message.get("id") == self.counter:
                if "error" in message:
                    raise AssertionError(message["error"])
                return message["result"]
        raise TimeoutError("isolated MCP response deadline")

    def call(self, name: str, parameters: JsonObject) -> JsonObject:
        result = self.request("tools/call", {"name": name, "arguments": parameters})
        if result.get("isError"):
            raise AssertionError(result)
        text = next(block["text"] for block in result["content"] if block["type"] == "text")
        return json.loads(text)

    def close(self) -> None:
        self.process.stdin.close()
        self.process.wait(timeout=15)
        self.reader.join(timeout=2)
        self.process.stdout.close()
        self.errors.close()


class MCPTests(unittest.TestCase):
    def test_real_stdio_http_sqlite_new_and_legacy_tools_and_auth_validation(self) -> None:
        directory = case_directory("real-mcp")
        database = create_database(directory)
        raw = directory / "isolated-empty-raw"
        raw.mkdir()
        stop = directory / "api-stop.request"
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        token = "isolated-retrieval-test-token"
        environment = {**os.environ, "DB_PATH": str(database), "RAW_DIR": str(raw),
            "APP_HOST": "127.0.0.1", "APP_PORT": str(port), "API_TOKEN": token,
            "RETRIEVAL_TEST_STOP_FILE": str(stop), "PYTHONDONTWRITEBYTECODE": "1",
            "RAG_EMBEDDING_MANIFEST": "", "RAG_RERANKER_MANIFEST": ""}
        before = file_sha(database)
        client = None
        api_exit = mcp_exit = None
        statuses: dict[str, int] = {}
        with (directory / "api.stdout.txt").open("w", encoding="utf-8") as output, (directory / "api.stderr.txt").open("w", encoding="utf-8") as errors:
            server = subprocess.Popen(python_command("-m", "tests.retrieval.api_server"), cwd=ROOT,
                                      env=environment, stdout=output, stderr=errors)
            try:
                with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=3, trust_env=False) as http:
                    deadline = time.monotonic() + 20
                    while time.monotonic() < deadline:
                        try:
                            healthy = http.get("/health")
                            if healthy.status_code == 200:
                                break
                        except httpx.RequestError:
                            time.sleep(.05)
                    else:
                        self.fail("isolated actual uvicorn did not become healthy")
                    statuses["missing_token"] = http.post("/api/retrieve", json={"query": "P5-35"}).status_code
                    self.assertIn(statuses["missing_token"], (401, 403))
                    headers = {"Authorization": f"Bearer {token}"}
                    for label, invalid in (("oversized", {"query": "x" * 2001}), ("bad_mode", {"query": "x", "mode": "unknown"}),
                                            ("bad_subject", {"query": "x", "subject": "other"}), ("bad_limit", {"query": "x", "limit": 21})):
                        statuses[label] = http.post("/api/retrieve", headers=headers, json=invalid).status_code
                        self.assertEqual(statuses[label], 422)
                    client = StdioClient(environment, directory)
                    initialized = client.request("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                        "clientInfo": {"name": "retrieval-test-client", "version": "1"}})
                    self.assertIn("protocolVersion", initialized)
                    client.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
                    listed = client.request("tools/list", {})
                    tools = {tool["name"]: tool for tool in listed["tools"]}
                    self.assertEqual(set(tools), {"list_documents", "search_documents", "get_document", "reindex_documents", "search_knowledge"})
                    self.assertEqual(tools["search_documents"]["inputSchema"]["required"], ["query"])
                    self.assertEqual(tools["search_documents"]["inputSchema"]["properties"]["limit"]["default"], 5)
                    self.assertEqual(tools["reindex_documents"]["inputSchema"]["properties"]["full"]["default"], False)
                    documents = client.call("list_documents", {})
                    self.assertEqual(len(documents["items"]), 2)
                    old = client.call("search_documents", {"query": "P5-35"})
                    self.assertEqual(old["items"][0]["chunk_id"], 2)
                    exact = client.call("search_knowledge", {"query": "P5-35", "mode": "lexical"})
                    self.assertEqual(exact["items"][0]["chunk_id"], 2)
                    self.assertEqual(exact["items"][0]["source_path"], "fixture-a.txt")
                    self.assertIsNone(exact["items"][0]["source_info"])
                    chinese = client.call("search_knowledge", {"query": "如何排查电机过热", "mode": "lexical"})
                    self.assertEqual({item["chunk_id"] for item in chinese["items"]}, {2, 3, 4})
                    absent = client.call("search_knowledge", {"query": "quantum banana actuator", "mode": "lexical"})
                    self.assertEqual(absent["items"], [])
                    degraded = client.call("search_knowledge", {"query": "P5-35"})
                    self.assertEqual(degraded["metadata"]["requested_mode"], "hybrid")
                    self.assertEqual(degraded["metadata"]["effective_mode"], "lexical")
                    self.assertIn("active_model_missing", degraded["metadata"]["reasons"])
                    filtered = client.call("search_knowledge", {"query": "P5-35", "category": "beta", "document_id": 2})
                    self.assertEqual([item["chunk_id"] for item in filtered["items"]], [3])
                    source = client.call("get_document", {"document_id": exact["items"][0]["document_id"]})
                    self.assertIn(exact["items"][0]["content"], source["content"])
                    bad = client.request("tools/call", {"name": "search_knowledge", "arguments": {"query": "x", "mode": "bad"}})
                    self.assertTrue(bad.get("isError"))
            finally:
                if client is not None:
                    save_json(directory / "mcp-transcript.json", {"messages": client.transcript})
                    client.close()
                    mcp_exit = client.process.returncode
                stop.touch()
                server.wait(timeout=20)
                api_exit = server.returncode
                save_json(directory / "surface-evidence.json", {"port": port, "api_pid": server.pid,
                    "mcp_pid": client.process.pid if client else None, "api_exit": api_exit,
                    "mcp_exit": mcp_exit, "http_statuses": statuses, "database_before": before,
                    "database_after": file_sha(database), "raw_files": len(list(raw.iterdir())),
                    "reindex_called": False})
        self.assertEqual((api_exit, mcp_exit), (0, 0))
        self.assertEqual(file_sha(database), before)
