from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import uvicorn


def main() -> None:
    server = uvicorn.Server(uvicorn.Config("app.main:app", host="127.0.0.1",
                                         port=int(os.environ["APP_PORT"]), log_level="warning"))
    stop = Path(os.environ["RETRIEVAL_TEST_STOP_FILE"])

    def observe_stop() -> None:
        while not stop.exists():
            time.sleep(.05)
        server.should_exit = True

    thread = threading.Thread(target=observe_stop, daemon=True)
    thread.start()
    server.run()


if __name__ == "__main__":
    main()
