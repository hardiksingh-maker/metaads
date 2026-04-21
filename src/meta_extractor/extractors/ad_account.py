"""Ad account resolution and ad-account-level metadata."""
from __future__ import annotations

import logging
from typing import Iterable

from .. import fields as F
from ..client import MetaAPIError
from .base import BaseExtractor


log = logging.getLogger("meta_extractor.extract.ad_account")


class AdAccountResolver:
    """Enumerate ad-account ids to process.

    Priority:
      1. Explicit list (settings.ad_account_ids)
      2. All accounts reachable under a business (owned + client)
      3. /me/adaccounts
    """

    def __init__(self, client, business_id: str | None, explicit: list[str]):
        self.client = client
        self.business_id = business_id
        self.explicit = explicit

    def resolve(self) -> list[str]:
        if self.explicit:
            return [aid if aid.startswith("act_") else f"act_{aid}" for aid in self.explicit]

        ids: list[str] = []
        if self.business_id:
            for source in ("owned_ad_accounts", "client_ad_accounts"):
                try:
                    for row in self.client.paginate(
                        f"/{self.business_id}/{source}",
                        params={"fields": "id,account_id,name"},
                    ):
                        if row.get("id"):
                            ids.append(row["id"])
                except MetaAPIError as e:
                    log.warning("could not list %s: %s", source, e)
        else:
            try:
                for row in self.client.paginate(
                    "/me/adaccounts", params={"fields": "id,account_id,name"}
                ):
                    if row.get("id"):
                        ids.append(row["id"])
            except MetaAPIError as e:
                log.error("could not list /me/adaccounts: %s", e)
                raise

        # Dedup, preserve order.
        seen: set[str] = set()
        unique: list[str] = []
        for aid in ids:
            if aid not in seen:
                seen.add(aid)
                unique.append(aid)
        return unique


class AdAccountExtractor(BaseExtractor):
    entity = "ad_accounts"

    def run(self, ad_account_ids: Iterable[str]) -> int:
        n = 0
        for aid in ad_account_ids:
            try:
                row = self.client.get(f"/{aid}", fields=",".join(F.AD_ACCOUNT_FIELDS))
                self._emit(row, parent=aid)
                n += 1
            except MetaAPIError as e:
                self.storage.record_error(f"ad_accounts:{aid}", f"{e.status}: {e}")
                log.error("failed to fetch %s: %s", aid, e)
        return n
