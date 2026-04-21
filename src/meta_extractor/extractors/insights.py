"""Insights extraction using async report jobs.

For anything but trivial accounts we MUST use the async job endpoint:
    POST /{account_id}/insights  →  {report_run_id}
    GET  /{report_run_id}        →  poll status
    GET  /{report_run_id}/insights → paginated results

We run insights at the ad-account level, per-breakdown, with daily
time_increment so downstream systems can aggregate freely.
"""
from __future__ import annotations

import json
import logging
import time
from typing import Iterable, Optional

from .. import fields as F
from ..client import MetaAPIError
from .base import BaseExtractor


log = logging.getLogger("meta_extractor.extract.insights")


class InsightsExtractor(BaseExtractor):
    entity = "insights"

    # Poll the async job every POLL_INTERVAL seconds, up to MAX_POLL_SECONDS.
    POLL_INTERVAL = 10
    MAX_POLL_SECONDS = 3600

    def run(
        self,
        ad_account_id: str,
        *,
        since: str,
        until: str,
        level: str = "ad",
        breakdowns: Optional[Iterable[list[str]]] = None,
        time_increment: str = "1",
        action_attribution_windows: Iterable[str] = ("1d_view", "7d_click"),
    ) -> int:
        brks = list(breakdowns) if breakdowns is not None else F.INSIGHTS_BREAKDOWNS
        total = 0
        for breakdown in brks:
            entity_name = self._entity_for(level, breakdown)
            try:
                n = self._run_one(
                    ad_account_id,
                    since=since,
                    until=until,
                    level=level,
                    breakdowns=breakdown,
                    time_increment=time_increment,
                    action_attribution_windows=list(action_attribution_windows),
                    entity_name=entity_name,
                )
                total += n
                log.info(
                    "insights %s level=%s breakdown=%s rows=%d",
                    ad_account_id, level, breakdown or "-", n,
                )
            except MetaAPIError as e:
                self.storage.record_error(
                    f"insights:{ad_account_id}:{level}:{breakdown}",
                    f"{e.status}/{e.error_code}: {e}",
                )
                log.error(
                    "insights failed %s level=%s breakdown=%s: %s",
                    ad_account_id, level, breakdown, e,
                )
        return total

    # ---- internals --------------------------------------------------------

    @staticmethod
    def _entity_for(level: str, breakdown: list[str]) -> str:
        suffix = "_".join(breakdown) if breakdown else "total"
        return f"insights_{level}_{suffix}"

    def _run_one(
        self,
        ad_account_id: str,
        *,
        since: str,
        until: str,
        level: str,
        breakdowns: list[str],
        time_increment: str,
        action_attribution_windows: list[str],
        entity_name: str,
    ) -> int:
        params: dict = {
            "level": level,
            "fields": ",".join(F.INSIGHTS_FIELDS),
            "time_range": json.dumps({"since": since, "until": until}),
            "time_increment": time_increment,
            "action_attribution_windows": json.dumps(action_attribution_windows),
        }
        if breakdowns:
            params["breakdowns"] = ",".join(breakdowns)

        # Kick off async job.
        job = self.client.request(
            "POST",
            f"/{ad_account_id}/insights",
            data=params,
        )
        run_id = job.get("report_run_id")
        if not run_id:
            raise MetaAPIError(
                "async insights did not return report_run_id",
                status=200,
                payload=job,
            )

        # Poll.
        status = self._wait_for_job(run_id)
        if status != "Job Completed":
            raise MetaAPIError(
                f"async insights job finished with status={status!r}",
                status=200,
                payload={"report_run_id": run_id, "status": status},
            )

        # Pull rows.
        n = 0
        parent = f"{ad_account_id}:{level}:{'+'.join(breakdowns) or 'total'}"
        for row in self.client.paginate(f"/{run_id}/insights"):
            self._emit(row, entity=entity_name, parent=parent)
            n += 1
        return n

    def _wait_for_job(self, run_id: str) -> str:
        deadline = time.time() + self.MAX_POLL_SECONDS
        last_status = ""
        while time.time() < deadline:
            body = self.client.get(
                f"/{run_id}",
                fields="async_status,async_percent_completion,report_run_id",
            )
            last_status = body.get("async_status") or ""
            pct = body.get("async_percent_completion")
            log.debug("insights job %s status=%s pct=%s", run_id, last_status, pct)
            if last_status in ("Job Completed", "Job Failed", "Job Skipped"):
                return last_status
            time.sleep(self.POLL_INTERVAL)
        return last_status or "Job Timeout"
