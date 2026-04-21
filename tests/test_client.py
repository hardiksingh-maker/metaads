"""GraphClient tests — uses a mock Session, no network."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from meta_extractor.client import GraphClient, MetaAPIError
from meta_extractor.config import Settings
from meta_extractor.logger import ApiCallLog


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        access_token="TEST",
        api_version="v21.0",
        output_dir=tmp_path / "data",
        log_dir=tmp_path / "logs",
        max_retries=2,
    )


def _response(body, status: int = 200, headers: dict | None = None):
    resp = MagicMock()
    resp.status_code = status
    resp.content = json.dumps(body).encode()
    resp.text = json.dumps(body)
    resp.json.return_value = body
    resp.headers = headers or {}
    return resp


def test_paginate_follows_next(tmp_path: Path):
    settings = _settings(tmp_path)
    with ApiCallLog(settings.log_dir / "t.jsonl") as log:
        c = GraphClient(settings, log)
        c.session = MagicMock()
        c.session.request.side_effect = [
            _response(
                {
                    "data": [{"id": "1"}, {"id": "2"}],
                    "paging": {
                        "cursors": {"after": "a1"},
                        "next": "https://graph.facebook.com/v21.0/x?after=a1&access_token=TEST",
                    },
                }
            ),
            _response({"data": [{"id": "3"}], "paging": {}}),
        ]
        rows = list(c.paginate("/act_1/campaigns"))
    assert [r["id"] for r in rows] == ["1", "2", "3"]
    assert c.session.request.call_count == 2


def test_raises_on_api_error(tmp_path: Path):
    settings = _settings(tmp_path)
    settings.max_retries = 1  # no retry
    with ApiCallLog(settings.log_dir / "t2.jsonl") as log:
        c = GraphClient(settings, log)
        c.session = MagicMock()
        c.session.request.return_value = _response(
            {"error": {"message": "Invalid token", "code": 190, "type": "OAuthException"}},
            status=401,
        )
        try:
            c.get("/me", fields="id")
        except MetaAPIError as e:
            assert e.status == 401
            assert e.error_code == 190
            assert not e.is_retryable
        else:
            raise AssertionError("expected MetaAPIError")


def test_access_token_scrubbed_from_log(tmp_path: Path):
    settings = _settings(tmp_path)
    log_path = settings.log_dir / "scrub.jsonl"
    with ApiCallLog(log_path) as log:
        c = GraphClient(settings, log)
        c.session = MagicMock()
        c.session.request.return_value = _response({"id": "123", "name": "me"})
        c.get("/me", fields="id,name")
    line = log_path.read_text().strip().splitlines()[0]
    assert "access_token" not in line
    assert "TEST" not in line


def test_parses_usage_headers(tmp_path: Path):
    settings = _settings(tmp_path)
    log_path = settings.log_dir / "usage.jsonl"
    with ApiCallLog(log_path) as log:
        c = GraphClient(settings, log)
        c.session = MagicMock()
        c.session.request.return_value = _response(
            {"id": "123"},
            headers={
                "X-App-Usage": '{"call_count":3,"total_cputime":1,"total_time":1}',
                "X-Business-Use-Case-Usage": '{"42": [{"type":"ads_management","call_count":5,"total_cputime":1,"total_time":1,"estimated_time_to_regain_access":0}]}',
            },
        )
        c.get("/me")
    rec = json.loads(log_path.read_text().strip().splitlines()[0])
    assert "X-App-Usage" in rec["usage_headers"]
    assert "X-Business-Use-Case-Usage" in rec["usage_headers"]
