"""Business Manager / portfolio extraction."""
from __future__ import annotations

import logging

from .. import fields as F
from .base import BaseExtractor


log = logging.getLogger("meta_extractor.extract.business")


class BusinessExtractor(BaseExtractor):
    entity = "businesses"

    def run(self, business_id: str | None = None) -> int:
        n = 0
        if business_id:
            row = self.client.get(f"/{business_id}", fields=",".join(F.BUSINESS_FIELDS))
            self._emit(row)
            n = 1
        else:
            n = self._safe_iter("/me/businesses", fields=F.BUSINESS_FIELDS)
        return n


class BusinessUsersExtractor(BaseExtractor):
    entity = "business_users"

    def run(self, business_id: str) -> int:
        return self._safe_iter(
            f"/{business_id}/business_users",
            fields=["id", "name", "email", "role", "pending_email"],
            parent=business_id,
        )


class BusinessPagesExtractor(BaseExtractor):
    entity = "business_pages"

    def run(self, business_id: str) -> int:
        n = 0
        for source in ("owned_pages", "client_pages"):
            n += self._safe_iter(
                f"/{business_id}/{source}",
                fields=F.PAGE_FIELDS,
                parent=business_id,
                extra={"__source": source},  # harmless no-op param; Meta ignores
                entity="business_pages",
            )
        return n


class InstagramAccountsExtractor(BaseExtractor):
    entity = "instagram_business_accounts"

    def run(self, business_id: str) -> int:
        return self._safe_iter(
            f"/{business_id}/instagram_business_accounts",
            fields=["id", "username", "name", "profile_pic", "followers_count", "follows_count", "media_count"],
            parent=business_id,
        )


class ProductCatalogsExtractor(BaseExtractor):
    entity = "product_catalogs"

    def run(self, business_id: str) -> int:
        return self._safe_iter(
            f"/{business_id}/owned_product_catalogs",
            fields=F.PRODUCT_CATALOG_FIELDS,
            parent=business_id,
        )
