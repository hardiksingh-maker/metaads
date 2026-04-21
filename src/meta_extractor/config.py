"""Runtime configuration loaded from environment / .env."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv


def _parse_csv(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass
class Settings:
    access_token: str
    api_version: str = "v21.0"
    base_url: str = "https://graph.facebook.com"
    business_id: Optional[str] = None
    ad_account_ids: list[str] = field(default_factory=list)
    output_dir: Path = Path("./data")
    log_dir: Path = Path("./logs")
    insights_since: str = ""
    insights_until: str = ""
    # Safety knobs
    request_timeout: float = 60.0
    max_retries: int = 6
    page_size: int = 200
    # Floor of tokens left before we proactively back off (percent).
    rate_limit_floor_pct: float = 10.0

    @property
    def graph_url(self) -> str:
        return f"{self.base_url}/{self.api_version}"

    @classmethod
    def from_env(cls, env_file: str | None = ".env") -> "Settings":
        if env_file and Path(env_file).exists():
            load_dotenv(env_file)
        else:
            load_dotenv()

        token = os.environ.get("META_ACCESS_TOKEN", "").strip()
        if not token:
            raise RuntimeError(
                "META_ACCESS_TOKEN is required. Provide a System User access token "
                "with ads_read, ads_management, business_management, read_insights, "
                "and pages_read_engagement scopes."
            )

        today = date.today()
        since = os.environ.get("META_INSIGHTS_SINCE", "").strip()
        until = os.environ.get("META_INSIGHTS_UNTIL", "").strip()
        if not since:
            since = (today - timedelta(days=90)).isoformat()
        if not until:
            until = today.isoformat()

        return cls(
            access_token=token,
            api_version=os.environ.get("META_API_VERSION", "v21.0").strip() or "v21.0",
            business_id=(os.environ.get("META_BUSINESS_ID") or "").strip() or None,
            ad_account_ids=_parse_csv(os.environ.get("META_AD_ACCOUNT_IDS")),
            output_dir=Path(os.environ.get("META_OUTPUT_DIR", "./data")),
            log_dir=Path(os.environ.get("META_LOG_DIR", "./logs")),
            insights_since=since,
            insights_until=until,
        )
