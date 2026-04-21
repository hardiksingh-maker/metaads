"""JSONL writers for extracted rows.

Layout:
    {output_dir}/{run_id}/{entity}.jsonl
    {output_dir}/{run_id}/manifest.json

One row = one JSON object per line. Every row is wrapped with:
    _extracted_at : ISO-8601 timestamp
    _entity       : entity name (e.g. "campaigns")
    _parent       : parent id (e.g. "act_123...") when relevant
The original Meta payload is merged in alongside these fields.
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


def _ts() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class WriterStats:
    rows: int = 0
    bytes_written: int = 0


class JsonlWriter:
    def __init__(self, path: Path, entity: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.entity = entity
        self._fh = path.open("a", encoding="utf-8")
        self._lock = threading.Lock()
        self.stats = WriterStats()

    def write(self, row: dict[str, Any], *, parent: Optional[str] = None) -> None:
        enriched = {
            "_extracted_at": _ts(),
            "_entity": self.entity,
        }
        if parent:
            enriched["_parent"] = parent
        enriched.update(row)
        line = json.dumps(enriched, separators=(",", ":"), ensure_ascii=False) + "\n"
        with self._lock:
            self._fh.write(line)
            self._fh.flush()
            self.stats.rows += 1
            self.stats.bytes_written += len(line)

    def close(self) -> None:
        with self._lock:
            try:
                self._fh.close()
            except Exception:
                pass


@dataclass
class RunManifest:
    run_id: str
    started_at: str = field(default_factory=_ts)
    finished_at: Optional[str] = None
    api_version: str = ""
    business_id: Optional[str] = None
    ad_account_ids: list[str] = field(default_factory=list)
    entities: dict[str, int] = field(default_factory=dict)
    errors: list[dict[str, Any]] = field(default_factory=list)


class Storage:
    """Owns one run directory and issues writers per entity."""

    def __init__(self, output_dir: Path, run_id: str) -> None:
        self.root = output_dir / run_id
        self.root.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self._writers: dict[str, JsonlWriter] = {}
        self._lock = threading.Lock()
        self.manifest = RunManifest(run_id=run_id)

    def writer(self, entity: str) -> JsonlWriter:
        with self._lock:
            w = self._writers.get(entity)
            if w is None:
                w = JsonlWriter(self.root / f"{entity}.jsonl", entity)
                self._writers[entity] = w
            return w

    def record_error(self, context: str, error: str) -> None:
        with self._lock:
            self.manifest.errors.append(
                {"ts": _ts(), "context": context, "error": error}
            )

    def close(self) -> None:
        with self._lock:
            self.manifest.finished_at = _ts()
            for entity, w in self._writers.items():
                self.manifest.entities[entity] = w.stats.rows
                w.close()
            (self.root / "manifest.json").write_text(
                json.dumps(self.manifest.__dict__, indent=2, default=str)
            )

    def __enter__(self) -> "Storage":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
