"""Structured logging for the extractor.

Two sinks:
  * Human-readable stdout log (INFO/DEBUG).
  * JSONL API-call log written alongside extraction output. Every Graph API
    request gets one line: url, status, duration, response headers that matter
    (notably X-Business-Use-Case-Usage, X-Ad-Account-Usage, X-App-Usage),
    row count, and any error detail.
"""
from __future__ import annotations

import json
import logging
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional


def get_logger(name: str = "meta_extractor", level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(level)
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-5s %(name)s: %(message)s")
    )
    logger.addHandler(handler)
    logger.propagate = False
    return logger


@dataclass
class ApiCallRecord:
    ts: float
    method: str
    url: str
    params: dict[str, Any]
    status: int
    duration_ms: int
    row_count: Optional[int] = None
    attempt: int = 1
    error: Optional[str] = None
    usage_headers: dict[str, str] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(asdict(self), separators=(",", ":"))


class ApiCallLog:
    """Append-only JSONL log for every Graph API call."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._fh = path.open("a", encoding="utf-8")
        self._lock = threading.Lock()

    def record(self, rec: ApiCallRecord) -> None:
        line = rec.to_json()
        with self._lock:
            self._fh.write(line + "\n")
            self._fh.flush()

    def close(self) -> None:
        with self._lock:
            try:
                self._fh.close()
            except Exception:
                pass

    def __enter__(self) -> "ApiCallLog":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


def now_ms() -> int:
    return int(time.time() * 1000)
