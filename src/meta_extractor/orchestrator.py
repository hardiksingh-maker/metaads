"""Top-level orchestration: drive every extractor in order and account."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .client import GraphClient
from .config import Settings
from .extractors.ad_account import AdAccountExtractor, AdAccountResolver
from .extractors.audiences import CustomAudiencesExtractor, SavedAudiencesExtractor
from .extractors.base import ExtractionContext
from .extractors.business import (
    BusinessExtractor,
    BusinessPagesExtractor,
    BusinessUsersExtractor,
    InstagramAccountsExtractor,
    ProductCatalogsExtractor,
)
from .extractors.campaigns import (
    AdCreativesExtractor,
    AdImagesExtractor,
    AdSetsExtractor,
    AdVideosExtractor,
    AdsExtractor,
    CampaignsExtractor,
)
from .extractors.insights import InsightsExtractor
from .extractors.pixels import CustomConversionsExtractor, PixelsExtractor
from .logger import ApiCallLog, get_logger
from .storage import Storage


log = get_logger()


def _new_run_id() -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{ts}-{uuid.uuid4().hex[:8]}"


def run(settings: Settings, *, run_id: Optional[str] = None) -> Path:
    run_id = run_id or _new_run_id()
    api_log_path = settings.log_dir / f"{run_id}.api.jsonl"

    log.info("meta-extract run=%s api=%s", run_id, settings.api_version)
    with ApiCallLog(api_log_path) as api_log, Storage(settings.output_dir, run_id) as storage:
        storage.manifest.api_version = settings.api_version
        storage.manifest.business_id = settings.business_id
        client = GraphClient(settings, api_log)
        ctx = ExtractionContext(client=client, storage=storage)

        # 1. Business manager surface (optional).
        if settings.business_id:
            n = BusinessExtractor(ctx).run(settings.business_id)
            log.info("businesses: %d", n)
            BusinessUsersExtractor(ctx).run(settings.business_id)
            BusinessPagesExtractor(ctx).run(settings.business_id)
            InstagramAccountsExtractor(ctx).run(settings.business_id)
            ProductCatalogsExtractor(ctx).run(settings.business_id)
        else:
            BusinessExtractor(ctx).run()

        # 2. Resolve which ad accounts to process.
        resolver = AdAccountResolver(
            client,
            business_id=settings.business_id,
            explicit=settings.ad_account_ids,
        )
        ad_account_ids = resolver.resolve()
        storage.manifest.ad_account_ids = ad_account_ids
        log.info("resolved %d ad account(s)", len(ad_account_ids))

        if not ad_account_ids:
            log.warning("no ad accounts found; nothing to extract")
            return storage.root

        # 3. Per-account metadata.
        AdAccountExtractor(ctx).run(ad_account_ids)

        # 4. Per-account hierarchical + ancillary data.
        for aid in ad_account_ids:
            log.info("=== %s ===", aid)
            CampaignsExtractor(ctx).run(aid)
            AdSetsExtractor(ctx).run(aid)
            AdsExtractor(ctx).run(aid)
            AdCreativesExtractor(ctx).run(aid)
            AdImagesExtractor(ctx).run(aid)
            AdVideosExtractor(ctx).run(aid)
            CustomAudiencesExtractor(ctx).run(aid)
            SavedAudiencesExtractor(ctx).run(aid)
            PixelsExtractor(ctx).run(aid)
            CustomConversionsExtractor(ctx).run(aid)

            # 5. Insights — run per level so downstream can join freely.
            insights = InsightsExtractor(ctx)
            for level in ("account", "campaign", "adset", "ad"):
                insights.run(
                    aid,
                    since=settings.insights_since,
                    until=settings.insights_until,
                    level=level,
                )

        log.info(
            "run=%s complete; wrote to %s; api log %s",
            run_id, storage.root, api_log_path,
        )
        return storage.root
