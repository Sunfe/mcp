from __future__ import annotations

import atexit
import importlib.metadata
import math
import multiprocessing
import os
import threading
from collections.abc import Sequence
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from typing import Literal, assert_never

from pydantic import Field

from app.rag.assets import verify_assets
from app.rag.models import BATCH_SIZE, PASSAGE_CHARS, Frozen, ModelSpec, RagError


class Job(Frozen):
    texts: tuple[str, ...] = Field(max_length=20)
    query: str | None = None


class Reply(Frozen):
    status: Literal["ready", "ok", "error"]
    vectors: tuple[tuple[float, ...], ...] = ()
    scores: tuple[float, ...] = ()
    code: str | None = None


def worker(channel: Connection, spec_json: str) -> None:
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    try:
        spec = ModelSpec.model_validate_json(spec_json)
        verify_assets(spec)
        if importlib.metadata.version("fastembed") != spec.library_version:
            raise RagError("model_library_version_mismatch")
        from fastembed import TextEmbedding
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        match spec.kind:
            case "embedding":
                if spec.name == "BAAI/bge-base-zh-v1.5":
                    from fastembed.common.model_description import ModelSource, PoolingType

                    TextEmbedding.add_custom_model(
                        model=spec.name, pooling=PoolingType.CLS, normalization=True,
                        sources=ModelSource(hf="Xenova/bge-base-zh-v1.5"),
                        dim=768, model_file="onnx/model.onnx",
                    )
                model = TextEmbedding(model_name=spec.name, specific_model_path=spec.directory,
                                      local_files_only=True, threads=2, providers=["CPUExecutionProvider"])
            case "reranker":
                model = TextCrossEncoder(model_name=spec.name, specific_model_path=spec.directory,
                                         local_files_only=True, threads=2, providers=["CPUExecutionProvider"])
            case unreachable:
                assert_never(unreachable)
        channel.send(Reply(status="ready").model_dump_json())
        while True:
            job = Job.model_validate_json(channel.recv())
            match spec.kind:
                case "embedding":
                    vectors = tuple(tuple(float(value) for value in vector) for vector in model.embed(job.texts, batch_size=BATCH_SIZE, parallel=None))
                    response = Reply(status="ok", vectors=vectors)
                case "reranker":
                    scores = tuple(float(value) for value in model.rerank(job.query or "", job.texts, batch_size=BATCH_SIZE))
                    response = Reply(status="ok", scores=scores)
                case unreachable:
                    assert_never(unreachable)
            channel.send(response.model_dump_json())
    except EOFError:
        return
    except (ImportError, importlib.metadata.PackageNotFoundError, OSError, ValueError, RuntimeError):
        try:
            channel.send(Reply(status="error", code="local_model_failed").model_dump_json())
        except (OSError, EOFError):
            return
    finally:
        channel.close()


class LocalModel:
    def __init__(self, spec: ModelSpec, *, startup_seconds: float = 60, request_seconds: float = 10) -> None:
        self.spec = spec
        self.startup_seconds = startup_seconds
        self.request_seconds = request_seconds
        self._slot = threading.Lock()
        self._channel: Connection | None = None
        self._process: BaseProcess | None = None
        atexit.register(self.close)

    def close(self) -> None:
        if self._channel is not None:
            self._channel.close()
            self._channel = None
        if self._process is not None:
            if self._process.is_alive():
                self._process.terminate()
            self._process.join(timeout=2)
            if self._process.is_alive():
                self._process.kill()
                self._process.join(timeout=2)
            self._process.close()
            self._process = None

    def _receive(self, timeout: float) -> Reply:
        channel = self._channel
        if channel is None or not channel.poll(timeout):
            raise RagError("model_timeout")
        reply = Reply.model_validate_json(channel.recv())
        if reply.status == "error":
            raise RagError(reply.code or "local_model_failed")
        return reply

    def _call(self, job: Job) -> Reply:
        if not self._slot.acquire(blocking=False):
            raise RagError("model_busy")
        try:
            if self._process is None:
                verify_assets(self.spec)
                context = multiprocessing.get_context("spawn")
                parent, child = context.Pipe()
                self._channel = parent
                self._process = context.Process(target=worker, args=(child, self.spec.model_dump_json()), daemon=True)
                self._process.start()
                child.close()
                if self._receive(self.startup_seconds).status != "ready":
                    raise RagError("model_startup_invalid")
            channel = self._channel
            if channel is None:
                raise RagError("model_channel_closed")
            channel.send(job.model_dump_json())
            response = self._receive(self.request_seconds)
            if response.status != "ok":
                raise RagError("model_response_invalid")
            return response
        except (RagError, OSError, EOFError, ValueError) as error:
            self.close()
            if isinstance(error, RagError):
                raise
            raise RagError("model_worker_failed") from error
        finally:
            self._slot.release()

    def embed(self, texts: Sequence[str], *, query: bool = False) -> tuple[tuple[float, ...], ...]:
        if self.spec.kind != "embedding" or len(texts) > BATCH_SIZE:
            raise RagError("embedding_request_invalid")
        prefix = self.spec.query_prefix if query else self.spec.passage_prefix
        response = self._call(Job(texts=tuple((prefix + text)[:PASSAGE_CHARS] for text in texts)))
        if len(response.vectors) != len(texts):
            raise RagError("embedding_count_mismatch")
        return response.vectors

    def rerank(self, query: str, texts: Sequence[str]) -> tuple[float, ...]:
        if self.spec.kind != "reranker" or len(texts) > 20:
            raise RagError("reranker_request_invalid")
        response = self._call(Job(query=query[:2000], texts=tuple(text[:PASSAGE_CHARS] for text in texts)))
        if len(response.scores) != len(texts) or any(not math.isfinite(score) for score in response.scores):
            raise RagError("reranker_output_invalid")
        return response.scores
