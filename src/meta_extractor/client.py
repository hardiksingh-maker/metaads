"""Meta Graph API HTTP client with retries, rate-limit handling, and logging."""
from __future__ import annotations

import logging
import time
from typing import Any, Iterable, Iterator, Optional
from urllib.parse import urljoin

import requests
from tenacity import (
    RetryError,
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from .config import Settings
from .logger import ApiCallLog, ApiCallRecord, now_ms
from .rate_limiter import RateLimiter


log = logging.getLogger("meta_extractor.client")


# Meta error codes worth retrying (transient / rate-limit).
# https://developers.facebook.com/docs/marketing-api/error-reference
RETRYABLE_ERROR_CODES = {
    1,     # Unknown / transient
    2,     # Service temporarily unavailable
    4,     # Application request limit reached
    17,    # User request limit reached
    32,    # Page request limit reached
    341,   # Application limit reached
    368,   # Temporarily blocked for policies violation
    613,   # Calls to this API have exceeded the rate limit
    80000, # There have been too many calls
    80004, # There have been too many calls
    80014, # Too many requests
}


class MetaAPIError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        status: int,
        error_code: Optional[int] = None,
        subcode: Optional[int] = None,
        payload: Any = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.error_code = error_code
        self.subcode = subcode
        self.payload = payload

    @property
    def is_retryable(self) -> bool:
        if self.status >= 500:
            return True
        if self.status == 429:
            return True
        if self.error_code in RETRYABLE_ERROR_CODES:
            return True
        return False


class GraphClient:
    """Thin wrapper over requests.Session that:
       * injects access_token into every call
       * follows cursor pagination via the `paginate()` generator
       * parses rate-limit headers and throttles proactively
       * logs every call to the ApiCallLog
       * retries transient failures with exponential backoff
    """

    def __init__(
        self,
        settings: Settings,
        api_log: ApiCallLog,
        rate_limiter: Optional[RateLimiter] = None,
    ) -> None:
        self.settings = settings
        self.api_log = api_log
        self.rate_limiter = rate_limiter or RateLimiter(
            floor_pct=100.0 - settings.rate_limit_floor_pct
        )
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Accept": "application/json",
                "User-Agent": "meta-extractor/0.1 (+https://graph.facebook.com)",
            }
        )

    # ---- low-level request ------------------------------------------------

    def _absolute_url(self, path: str) -> str:
        if path.startswith("http://") or path.startswith("https://"):
            return path
        base = self.settings.graph_url.rstrip("/") + "/"
        return urljoin(base, path.lstrip("/"))

    def request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
        data: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        url = self._absolute_url(path)
        q = dict(params or {})
        q.setdefault("access_token", self.settings.access_token)

        attempt = 0
        last_error: Optional[Exception] = None
        try:
            for retry_state in Retrying(
                stop=stop_after_attempt(self.settings.max_retries),
                wait=wait_exponential(multiplier=2, min=2, max=120),
                retry=retry_if_exception_type((MetaAPIError, requests.RequestException)),
                reraise=True,
            ):
                with retry_state:
                    attempt += 1
                    self.rate_limiter.wait_if_needed()
                    last_error = None
                    try:
                        return self._do_once(method, url, q, data, attempt)
                    except MetaAPIError as err:
                        last_error = err
                        if not err.is_retryable:
                            raise
                        # respect Retry-After-ish hints
                        if err.status == 429:
                            self.rate_limiter.register_retry_after(30.0)
                        raise
        except RetryError as e:  # pragma: no cover - tenacity rarely triggers this with reraise=True
            raise last_error or e
        # Unreachable: Retrying either returns from _do_once or raises.
        raise RuntimeError("unreachable")

    def _do_once(
        self,
        method: str,
        url: str,
        params: dict[str, Any],
        data: Optional[dict[str, Any]],
        attempt: int,
    ) -> dict[str, Any]:
        t0 = now_ms()
        usage: dict[str, str] = {}
        # Scrub the token from what we log to disk.
        safe_params = {k: v for k, v in params.items() if k != "access_token"}

        try:
            resp = self.session.request(
                method,
                url,
                params=params if method.upper() == "GET" else None,
                data=data if method.upper() != "GET" else None,
                timeout=self.settings.request_timeout,
            )
        except requests.RequestException as e:
            self.api_log.record(
                ApiCallRecord(
                    ts=time.time(),
                    method=method,
                    url=url,
                    params=safe_params,
                    status=0,
                    duration_ms=now_ms() - t0,
                    attempt=attempt,
                    error=f"{type(e).__name__}: {e}",
                )
            )
            raise

        usage = self.rate_limiter.update(resp.headers)
        try:
            body = resp.json() if resp.content else {}
        except ValueError:
            body = {"_raw": resp.text[:2048]}

        row_count: Optional[int] = None
        if isinstance(body, dict) and isinstance(body.get("data"), list):
            row_count = len(body["data"])

        # Log everything, success or fail.
        err_text: Optional[str] = None
        err_code: Optional[int] = None
        err_subcode: Optional[int] = None
        if resp.status_code >= 400 or (isinstance(body, dict) and "error" in body):
            err = body.get("error") if isinstance(body, dict) else None
            if isinstance(err, dict):
                err_text = err.get("message") or err.get("type") or str(err)
                err_code = err.get("code") if isinstance(err.get("code"), int) else None
                err_subcode = (
                    err.get("error_subcode")
                    if isinstance(err.get("error_subcode"), int)
                    else None
                )
            else:
                err_text = f"HTTP {resp.status_code}"

        self.api_log.record(
            ApiCallRecord(
                ts=time.time(),
                method=method,
                url=url,
                params=safe_params,
                status=resp.status_code,
                duration_ms=now_ms() - t0,
                row_count=row_count,
                attempt=attempt,
                error=err_text,
                usage_headers=usage,
            )
        )

        if err_text is not None:
            raise MetaAPIError(
                err_text,
                status=resp.status_code,
                error_code=err_code,
                subcode=err_subcode,
                payload=body,
            )
        if not isinstance(body, dict):
            raise MetaAPIError(
                f"Unexpected response body: {type(body).__name__}",
                status=resp.status_code,
                payload=body,
            )
        return body

    # ---- pagination -------------------------------------------------------

    def paginate(
        self,
        path: str,
        params: Optional[dict[str, Any]] = None,
    ) -> Iterator[dict[str, Any]]:
        """Yield rows from a cursor-paginated endpoint.

        Follows `paging.next` URLs verbatim — Meta bakes the cursor, access
        token, and limit into them, so we don't re-sign.
        """
        page_params = dict(params or {})
        page_params.setdefault("limit", self.settings.page_size)
        next_url: Optional[str] = None

        while True:
            if next_url:
                body = self.request("GET", next_url)
            else:
                body = self.request("GET", path, params=page_params)

            rows = body.get("data") or []
            if not isinstance(rows, list):
                log.warning("paginate: `data` missing or not a list for %s", path)
                return
            for row in rows:
                yield row

            paging = body.get("paging") or {}
            cursors = paging.get("cursors") or {}
            next_url = paging.get("next")
            if not next_url:
                return
            # Some endpoints repeat pages when `after` is missing; break to
            # avoid looping forever.
            if not cursors.get("after") and not next_url:
                return

    # ---- convenience ------------------------------------------------------

    def get(self, path: str, **params: Any) -> dict[str, Any]:
        return self.request("GET", path, params=params)

    def iter_all(self, path: str, **params: Any) -> Iterable[dict[str, Any]]:
        return self.paginate(path, params=params)
