"""Storage tests."""
from __future__ import annotations

import json
from pathlib import Path

from meta_extractor.storage import Storage


def test_jsonl_writer_round_trip(tmp_path: Path):
    with Storage(tmp_path, "run1") as s:
        w = s.writer("campaigns")
        w.write({"id": "1", "name": "foo"}, parent="act_123")
        w.write({"id": "2", "name": "bar"}, parent="act_123")
    lines = (tmp_path / "run1" / "campaigns.jsonl").read_text().splitlines()
    assert len(lines) == 2
    first = json.loads(lines[0])
    assert first["_entity"] == "campaigns"
    assert first["_parent"] == "act_123"
    assert first["id"] == "1"
    manifest = json.loads((tmp_path / "run1" / "manifest.json").read_text())
    assert manifest["entities"]["campaigns"] == 2
    assert manifest["run_id"] == "run1"


def test_records_errors(tmp_path: Path):
    with Storage(tmp_path, "run2") as s:
        s.record_error("ctx", "boom")
    manifest = json.loads((tmp_path / "run2" / "manifest.json").read_text())
    assert manifest["errors"][0]["error"] == "boom"
