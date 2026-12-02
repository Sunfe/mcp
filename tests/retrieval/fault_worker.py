from __future__ import annotations

import json
import os
import time
from multiprocessing.connection import Connection
from pathlib import Path

from app.rag.inference import Job, Reply
from app.rag.models import ModelSpec


def synthetic_worker(channel: Connection, spec_json: str) -> None:
    spec = ModelSpec.model_validate_json(spec_json)
    marker = Path(spec.directory) / "retrieval-worker-marker.json"
    first = not marker.exists()
    if spec.revision == "retrieval-startup-timeout":
        marker.write_text(json.dumps({"pid": os.getpid(), "phase": "startup"}), encoding="utf-8")
        time.sleep(45)
        return
    channel.send(Reply(status="ready").model_dump_json())
    try:
        while True:
            job = Job.model_validate_json(channel.recv())
            if first and spec.revision == "retrieval-request-timeout":
                marker.write_text(json.dumps({"pid": os.getpid(), "phase": "request"}), encoding="utf-8")
                time.sleep(45)
            channel.send(Reply(status="ok", vectors=tuple((1., 0.) for _text in job.texts)).model_dump_json())
    except EOFError:
        return
    finally:
        channel.close()
