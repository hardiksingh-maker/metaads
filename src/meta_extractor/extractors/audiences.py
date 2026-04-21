"""Custom and saved audiences."""
from __future__ import annotations

from .. import fields as F
from .base import BaseExtractor


class CustomAudiencesExtractor(BaseExtractor):
    entity = "custom_audiences"

    def run(self, ad_account_id: str) -> int:
        return self._safe_iter(
            f"/{ad_account_id}/customaudiences",
            fields=F.CUSTOM_AUDIENCE_FIELDS,
            parent=ad_account_id,
        )


class SavedAudiencesExtractor(BaseExtractor):
    entity = "saved_audiences"

    def run(self, ad_account_id: str) -> int:
        return self._safe_iter(
            f"/{ad_account_id}/saved_audiences",
            fields=[
                "id",
                "account",
                "name",
                "description",
                "targeting",
                "run_status",
                "sentence_lines",
                "time_created",
                "time_updated",
            ],
            parent=ad_account_id,
        )
