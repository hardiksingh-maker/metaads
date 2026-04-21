"""Base extractor: shared glue between Graph client and storage."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Iterable, Iterator, Optional

from ..client import GraphClient, MetaAPIError
from ..storage import Storage


log = logging.getLogger("meta_extractor.extract")


@dataclass
class ExtractionContext:
    client: GraphClient
    storage: Storage


class BaseExtractor:
    entity: str = ""

    def __init__(self, ctx: ExtractionContext) -> None:
        self.ctx = ctx
        self.client = ctx.client
        self.storage = ctx.storage

    # ---- helpers ----------------------------------------------------------

    def _iter(
        self,
        path: str,
        *,
        fields: list[str],
        extra: Optional[dict] = None,
    ) -> Iterator[dict]:
        params: dict = {"fields": ",".join(fields)}
        if extra:
            params.update(extra)
        yield from self.client.paginate(path, params=params)

    def _emit(self, row: dict, *, entity: Optional[str] = None, parent: Optional[str] = None) -> None:
        self.storage.writer(entity or self.entity).write(row, parent=parent)

    def _safe_iter(
        self,
        path: str,
        *,
        fields: list[str],
        parent: Optional[str] = None,
        extra: Optional[dict] = None,
        entity: Optional[str] = None,
    ) -> int:
        """Paginate, write, and count. Records and re-raises hard errors."""
        n = 0
        try:
            for row in self._iter(path, fields=fields, extra=extra):
                self._emit(row, entity=entity, parent=parent)
                n += 1
        except MetaAPIError as e:
            # Permission errors on optional objects shouldn't abort the run,
            # but we always record them.
            self.storage.record_error(
                context=f"{entity or self.entity}:{path}",
                error=f"{e.status}/{e.error_code}: {e}",
            )
            if e.status in (400, 403) and e.error_code in (100, 200, 270, 278):
                log.warning("skipping %s (permission/nonexistent): %s", path, e)
                return n
            raise
        return n

    # ---- contract ---------------------------------------------------------

    def run(self) -> int:  # pragma: no cover - overridden
        raise NotImplementedError
