from __future__ import annotations

import argparse
import hashlib
import os
import socket
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from time import monotonic, perf_counter, sleep

import httpx

from app.rag.models import load_spec
from tests.retrieval.support import ROOT, file_sha, python_command, save_json
from tests.retrieval.test_mcp_surface import StdioClient


def verify_response(response: dict, mode: str, model_key: str, reranker_key: str, expected_chunks: int) -> None:
    metadata = response["metadata"]
    if metadata["requested_mode"] != mode or metadata["effective_mode"] != mode or metadata["reasons"]:
        raise AssertionError(f"real requested {mode} path was degraded: {metadata}")
    if mode != "lexical" and (metadata["model_key"] != model_key or
                              metadata["covered_chunks"] != expected_chunks or metadata["total_chunks"] != expected_chunks):
        raise AssertionError("real semantic response lacks complete coverage of the bound model")
    if mode == "rerank" and metadata["reranker_key"] != reranker_key:
        raise AssertionError("real rerank response is not bound to the supplied reranker")
    if not response["items"]:
        raise AssertionError("real control query returned no results")
    for item in response["items"]:
        if hashlib.sha256(item["content"].encode("utf-8")).hexdigest() != item["content_sha256"]:
            raise AssertionError("real MCP content is not bound to its returned source hash")
        score = {"lexical": "lexical_score", "vector": "vector_score",
                 "hybrid": "fusion_score", "rerank": "rerank_score"}[mode]
        if item[score] is None:
            raise AssertionError(f"real {mode} result is missing its actual {score}")


def run_surface(directory: Path, database: Path, embedding_manifest: Path, reranker_manifest: Path) -> None:
    directory.mkdir(parents=True, exist_ok=False)
    fixture_raw = directory / "empty-raw"
    fixture_raw.mkdir()
    stop = directory / "stop.request"
    embedding = load_spec(embedding_manifest)
    reranker = load_spec(reranker_manifest)
    with closing(sqlite3.connect(database)) as conn:
        expected_chunks = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        control = conn.execute("SELECT d.id,d.category FROM documents d JOIN chunks c ON c.document_id=d.id WHERE c.content LIKE '%P5-35 是电机热保护阈值%' LIMIT 1").fetchone()
    if control is None:
        raise AssertionError("actual indexed retrieval control passage is unavailable")
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    token = "retrieval-model-test-token"
    environment = {**os.environ, "DB_PATH": str(database), "RAW_DIR": str(fixture_raw), "RAW_DIRS_FILE": "",
                   "APP_HOST": "127.0.0.1", "APP_PORT": str(port), "API_TOKEN": token,
                   "RETRIEVAL_TEST_STOP_FILE": str(stop), "PYTHONDONTWRITEBYTECODE": "1",
                   "RAG_EMBEDDING_MANIFEST": str(embedding_manifest), "RAG_RERANKER_MANIFEST": str(reranker_manifest),
                   "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "NO_PROXY": "127.0.0.1,localhost"}
    before = file_sha(database)
    client = None
    evidence = {"database": str(database), "database_before": before, "reindex_called": False,
                "embedding_key": embedding.key, "reranker_key": reranker.key,
                "cold_http": [], "warm_mcp": [], "passed": False}
    with (directory / "api.stdout.txt").open("w", encoding="utf-8") as output, (directory / "api.stderr.txt").open("w", encoding="utf-8") as errors:
        server = subprocess.Popen(python_command("-m", "tests.retrieval.api_server"), cwd=ROOT,
                                  env=environment, stdout=output, stderr=errors)
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=150, trust_env=False) as http:
                deadline = monotonic() + 25
                while monotonic() < deadline:
                    if server.poll() is not None:
                        raise AssertionError("actual isolated API exited before readiness")
                    try:
                        healthy = http.get("/health", timeout=.5)
                        if healthy.status_code == 200:
                            break
                    except httpx.RequestError as error:
                        evidence["readiness_last_connection_error"] = type(error).__name__
                    sleep(.05)
                else:
                    raise TimeoutError("actual isolated API did not become healthy")
                headers = {"Authorization": f"Bearer {token}"}
                for mode in ("vector", "rerank"):
                    started = perf_counter()
                    response = http.post("/api/retrieve", headers=headers,
                                         json={"query": "机柜散热风扇停转导致过热保护，应如何排查", "mode": mode, "limit": 3})
                    evidence["cold_http"].append({"mode": mode, "seconds": perf_counter() - started,
                                                  "status": response.status_code, "body": response.json()})
                    response.raise_for_status()
                    verify_response(response.json(), mode, embedding.key, reranker.key, expected_chunks)
                client = StdioClient(environment, directory)
                client.request("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                               "clientInfo": {"name": "retrieval-model-test-client", "version": "2"}})
                client.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
                discovered = client.request("tools/list", {})
                evidence["discovered_tools"] = discovered
                if {tool["name"] for tool in discovered["tools"]} != {
                    "list_documents", "search_documents", "get_document", "reindex_documents", "search_knowledge"
                }:
                    raise AssertionError("actual MCP discovery did not preserve the expected new and legacy tools")
                documents = client.call("list_documents", {})
                if len(documents["items"]) != expected_chunks:
                    raise AssertionError("actual legacy list tool omitted an original single-chunk retrieval document")
                client.call("search_documents", {"query": "P5-35"})
                for mode in ("lexical", "vector", "hybrid", "rerank"):
                    started = perf_counter()
                    response = client.call("search_knowledge", {"query": "P5-35", "mode": mode, "limit": 3})
                    evidence["warm_mcp"].append({"mode": mode, "seconds": perf_counter() - started, "response": response})
                    verify_response(response, mode, embedding.key, reranker.key, expected_chunks)
                    source = client.call("get_document", {"document_id": response["items"][0]["document_id"]})
                    if response["items"][0]["content"] not in source["content"]:
                        raise AssertionError("actual legacy get tool cannot resolve the real-mode result source")
                filtered = client.call("search_knowledge", {"query": "P5-35", "mode": "rerank", "document_id": control[0], "category": control[1]})
                if {item["document_id"] for item in filtered["items"]} != {control[0]} or filtered["metadata"]["reasons"]:
                    raise AssertionError("actual real-model MCP query did not preserve document/category filtering")
                verify_response(filtered, "rerank", embedding.key, reranker.key, 1)
                absent = client.call("search_knowledge", {"query": "QX-MARS-99999", "mode": "lexical"})
                if absent["items"] or absent["metadata"]["effective_mode"] != "lexical" or absent["metadata"]["reasons"]:
                    raise AssertionError("actual lexical no-hit query unexpectedly returned a passage")
                evidence["checks_complete"] = True
        finally:
            try:
                if client is not None:
                    save_json(directory / "mcp-transcript.json", {"messages": client.transcript})
                    try:
                        client.close()
                    except subprocess.TimeoutExpired:
                        evidence["mcp_forced_cleanup"] = True
                        client.process.kill()
                        client.process.wait(timeout=5)
                        raise
                    finally:
                        evidence["mcp_exit"] = client.process.returncode
            finally:
                stop.touch()
                try:
                    server.wait(timeout=25)
                except subprocess.TimeoutExpired:
                    evidence["api_forced_cleanup"] = True
                    server.kill()
                    server.wait(timeout=5)
                    raise
                finally:
                    evidence["api_exit"] = server.returncode
                    evidence["database_after"] = file_sha(database)
                    evidence["passed"] = (evidence.get("checks_complete") is True and evidence.get("mcp_exit") == 0 and
                                           evidence["api_exit"] == 0 and evidence["database_after"] == before and
                                           not evidence.get("mcp_forced_cleanup") and not evidence.get("api_forced_cleanup"))
                    save_json(directory / "real-surface-evidence.json", evidence)
    if not evidence["passed"]:
        raise AssertionError("actual real-model surface cleanup or database preservation failed")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-directory", required=True, type=Path)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--embedding-manifest", required=True, type=Path)
    parser.add_argument("--reranker-manifest", required=True, type=Path)
    arguments = parser.parse_args()
    run_surface(arguments.output_directory.resolve(), arguments.database.resolve(),
                arguments.embedding_manifest.resolve(), arguments.reranker_manifest.resolve())
    print(arguments.output_directory.resolve())


if __name__ == "__main__":
    main()
