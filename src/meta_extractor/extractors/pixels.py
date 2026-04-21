"""Pixels and custom conversions."""
from __future__ import annotations

from .. import fields as F
from .base import BaseExtractor


class PixelsExtractor(BaseExtractor):
    entity = "pixels"

    def run(self, ad_account_id: str) -> int:
        return self._safe_iter(
            f"/{ad_account_id}/adspixels",
            fields=F.PIXEL_FIELDS,
            parent=ad_account_id,
        )


class CustomConversionsExtractor(BaseExtractor):
    entity = "custom_conversions"

    def run(self, ad_account_id: str) -> int:
        return self._safe_iter(
            f"/{ad_account_id}/customconversions",
            fields=F.CUSTOM_CONVERSION_FIELDS,
            parent=ad_account_id,
        )
