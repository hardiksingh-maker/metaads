"""Campaigns, ad sets, and ads under an ad account."""
from __future__ import annotations

from .. import fields as F
from .base import BaseExtractor


class CampaignsExtractor(BaseExtractor):
    entity = "campaigns"

    def run(self, ad_account_id: str) -> int:
        return self._safe_iter(
            f"/{ad_account_id}/campaigns",
            fields=F.CAMPAIGN_FIELDS,
            parent=ad_account_id,
            extra={"effective_status": '["ACTIVE","PAUSED","ARCHIVED","DELETED","PENDING_REVIEW","DISAPPROVED","WITH_ISSUES","IN_PROCESS","PREAPPROVED"]'},
        )


class AdSetsExtractor(BaseExtractor):
    entity = "adsets"

    def run(self, ad_account_id: str) -> int:
        return self._safe_iter(
            f"/{ad_account_id}/adsets",
            fields=F.ADSET_FIELDS,
            parent=ad_account_id,
        )


class AdsExtractor(BaseExtractor):
    entity = "ads"

    def run(self, ad_account_id: str) -> int:
        return self._safe_iter(
            f"/{ad_account_id}/ads",
            fields=F.AD_FIELDS,
            parent=ad_account_id,
        )


class AdCreativesExtractor(BaseExtractor):
    entity = "ad_creatives"

    def run(self, ad_account_id: str) -> int:
        return self._safe_iter(
            f"/{ad_account_id}/adcreatives",
            fields=F.AD_CREATIVE_FIELDS,
            parent=ad_account_id,
        )


class AdImagesExtractor(BaseExtractor):
    entity = "ad_images"

    def run(self, ad_account_id: str) -> int:
        return self._safe_iter(
            f"/{ad_account_id}/adimages",
            fields=F.AD_IMAGE_FIELDS,
            parent=ad_account_id,
        )


class AdVideosExtractor(BaseExtractor):
    entity = "ad_videos"

    def run(self, ad_account_id: str) -> int:
        return self._safe_iter(
            f"/{ad_account_id}/advideos",
            fields=F.AD_VIDEO_FIELDS,
            parent=ad_account_id,
        )
