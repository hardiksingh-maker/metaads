"""Rate limiter tests — no network."""
from __future__ import annotations

import json

from meta_extractor.rate_limiter import RateLimiter


def test_app_usage_parsed():
    rl = RateLimiter(floor_pct=90.0)
    headers = {"X-App-Usage": json.dumps({"call_count": 17, "total_cputime": 3, "total_time": 2})}
    kept = rl.update(headers)
    assert "X-App-Usage" in kept
    metrics = {s.metric: s.value for s in rl.last_snapshots}
    assert metrics["call_count"] == 17


def test_business_use_case_usage_parsed():
    rl = RateLimiter(floor_pct=90.0)
    payload = {
        "12345": [
            {
                "type": "ads_insights",
                "call_count": 95,
                "total_cputime": 10,
                "total_time": 5,
                "estimated_time_to_regain_access": 2,
            }
        ]
    }
    rl.update({"X-Business-Use-Case-Usage": json.dumps(payload)})
    found = [s for s in rl.last_snapshots if s.source == "business_use_case"]
    assert found
    # floor is 90; call_count 95 should arm cooldown
    assert any(s.value >= 90 for s in found)


def test_ignores_malformed_json():
    rl = RateLimiter()
    # Must not raise
    rl.update({"X-App-Usage": "{not-json"})
    assert rl.last_snapshots == []
