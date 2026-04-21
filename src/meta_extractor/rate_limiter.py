"""Parse Meta rate-limit headers and throttle accordingly.

Meta returns three key headers:
  * X-App-Usage           — per-app quota (call_count, total_cputime, total_time)
  * X-Ad-Account-Usage    — per-ad-account (acc_id_util_pct, reset_time_duration)
  * X-Business-Use-Case-Usage — per-BUC: {business_id: [{type, call_count,
                                total_cputime, total_time, estimated_time_to_regain_access}]}

Strategy:
  * After every response, parse these headers.
  * Track the worst-case utilization percentage we've seen recently.
  * If any value exceeds `floor_pct` (default 90%), sleep for
    estimated_time_to_regain_access or a computed backoff before the next call.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional


log = logging.getLogger("meta_extractor.rate")


@dataclass
class UsageSnapshot:
    source: str  # "app" | "ad_account" | "business_use_case"
    entity_id: Optional[str]
    metric: str
    value: float
    reset_seconds: Optional[float] = None
    raw: dict[str, Any] = field(default_factory=dict)


class RateLimiter:
    """Tracks X-* usage headers and sleeps when we get too close to the limit."""

    def __init__(self, floor_pct: float = 90.0) -> None:
        self._lock = threading.Lock()
        self.floor_pct = floor_pct
        self.last_snapshots: list[UsageSnapshot] = []
        self._sleep_until: float = 0.0

    def wait_if_needed(self) -> None:
        with self._lock:
            remaining = self._sleep_until - time.time()
        if remaining > 0:
            log.warning("Rate-limit cooldown: sleeping %.1fs", remaining)
            time.sleep(remaining)

    def update(self, headers: Mapping[str, str]) -> dict[str, str]:
        """Update internal state from response headers. Returns the subset of
        headers we care about so callers can log them verbatim."""
        interesting = {
            k: headers[k]
            for k in ("X-App-Usage", "X-Ad-Account-Usage", "X-Business-Use-Case-Usage")
            if k in headers
        }

        snapshots: list[UsageSnapshot] = []
        snapshots.extend(self._parse_simple(headers.get("X-App-Usage"), "app"))
        snapshots.extend(
            self._parse_simple(headers.get("X-Ad-Account-Usage"), "ad_account")
        )
        snapshots.extend(self._parse_buc(headers.get("X-Business-Use-Case-Usage")))

        max_pct = 0.0
        max_reset = 0.0
        for snap in snapshots:
            if snap.value > max_pct:
                max_pct = snap.value
            if snap.reset_seconds and snap.reset_seconds > max_reset:
                max_reset = snap.reset_seconds

        with self._lock:
            self.last_snapshots = snapshots
            if max_pct >= self.floor_pct:
                # The API is about to block us; sleep for the reset window or
                # at least 60s to let counters drain.
                sleep_for = max(max_reset * 60.0, 60.0) if max_reset else 60.0
                self._sleep_until = max(self._sleep_until, time.time() + sleep_for)
                log.warning(
                    "Rate-limit utilization %.1f%% ≥ floor %.1f%%; scheduling %.0fs cooldown",
                    max_pct,
                    self.floor_pct,
                    sleep_for,
                )

        return interesting

    def register_retry_after(self, seconds: float) -> None:
        with self._lock:
            self._sleep_until = max(self._sleep_until, time.time() + seconds)

    # ---- parsing helpers --------------------------------------------------

    @staticmethod
    def _parse_json(raw: str | None) -> Any:
        if not raw:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            log.debug("Unparseable usage header: %s", raw)
            return None

    def _parse_simple(self, raw: str | None, source: str) -> list[UsageSnapshot]:
        data = self._parse_json(raw)
        if not isinstance(data, dict):
            return []
        out: list[UsageSnapshot] = []
        for metric in ("call_count", "total_cputime", "total_time"):
            v = data.get(metric)
            if isinstance(v, (int, float)):
                out.append(
                    UsageSnapshot(source=source, entity_id=None, metric=metric, value=float(v), raw=data)
                )
        return out

    def _parse_buc(self, raw: str | None) -> list[UsageSnapshot]:
        data = self._parse_json(raw)
        if not isinstance(data, dict):
            return []
        out: list[UsageSnapshot] = []
        for business_id, entries in data.items():
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                reset = entry.get("estimated_time_to_regain_access")
                for metric in ("call_count", "total_cputime", "total_time"):
                    v = entry.get(metric)
                    if isinstance(v, (int, float)):
                        out.append(
                            UsageSnapshot(
                                source="business_use_case",
                                entity_id=business_id,
                                metric=f"{entry.get('type', 'unknown')}:{metric}",
                                value=float(v),
                                reset_seconds=float(reset) if isinstance(reset, (int, float)) else None,
                                raw=entry,
                            )
                        )
        return out
