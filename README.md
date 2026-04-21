# meta-extractor

Exhaustive extraction agent for the **Meta Marketing API** (Graph API v21.0+).

Given a Business Manager and/or one or more Ad Accounts, it pulls every
piece of data Meta exposes, normalizes it to JSONL, and logs every HTTP call
(including `X-Business-Use-Case-Usage` / `X-App-Usage` / `X-Ad-Account-Usage`
headers) for auditability.

## What it extracts

Per Business Manager (if `META_BUSINESS_ID` is set):
- Business profile, business users
- Owned + client Pages, Instagram business accounts
- Owned product catalogs
- Owned + client ad accounts (used to seed per-account extraction)

Per Ad Account:
- Ad account metadata
- Campaigns, ad sets, ads (with full status set, including archived)
- Ad creatives, ad images, ad videos
- Custom audiences, saved audiences
- Ads pixels, custom conversions
- **Insights** via async report jobs at `account`, `campaign`, `adset`, `ad`
  level with per-day `time_increment`, across multiple breakdowns
  (age/gender, country, region, publisher_platform+platform_position,
  device_platform, impression_device).

Each row is written as JSON-per-line with `_extracted_at`, `_entity`, and
(where applicable) `_parent` injected. A `manifest.json` summarizes the run
and its per-entity row counts and errors.

## Install

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e .
```

## Configure

```bash
cp .env.example .env
# fill in META_ACCESS_TOKEN (System User, with
#   ads_read, ads_management, business_management, read_insights,
#   pages_read_engagement)
```

Optional:

```bash
META_BUSINESS_ID=123456789           # scope to one Business Manager
META_AD_ACCOUNT_IDS=1111,2222        # comma-separated (without act_ prefix)
META_INSIGHTS_SINCE=2025-01-01
META_INSIGHTS_UNTIL=2025-03-31
```

## Run

```bash
# Credential sanity check
meta-extract check

# Full extraction
meta-extract run -v

# Override a few knobs
meta-extract run \
  --business-id 123456789 \
  --ad-account 1111 --ad-account 2222 \
  --since 2025-01-01 --until 2025-03-31 \
  --output-dir ./data
```

Equivalent without an install:

```bash
python -m meta_extractor run -v
```

## Output layout

```
data/
  20260101T120000Z-ab12cd34/
    manifest.json
    businesses.jsonl
    ad_accounts.jsonl
    campaigns.jsonl
    adsets.jsonl
    ads.jsonl
    ad_creatives.jsonl
    ad_images.jsonl
    ad_videos.jsonl
    custom_audiences.jsonl
    saved_audiences.jsonl
    pixels.jsonl
    custom_conversions.jsonl
    insights_account_total.jsonl
    insights_campaign_age_gender.jsonl
    ...
logs/
  20260101T120000Z-ab12cd34.api.jsonl   # one line per Graph API call
```

`api.jsonl` records for every call: `method`, `url`, sanitized `params`
(access token stripped), `status`, `duration_ms`, `row_count`, `attempt`,
`error`, and the raw `X-App-Usage` / `X-Ad-Account-Usage` /
`X-Business-Use-Case-Usage` headers.

## Design notes

- **Pagination**: follows `paging.next` verbatim — Meta bakes the cursor
  and token into these URLs, so we don't re-sign.
- **Rate limits**: after every response we parse the usage headers. If any
  bucket crosses `rate_limit_floor_pct` (default 90%), the client schedules
  a cooldown based on `estimated_time_to_regain_access`. HTTP 429 also
  arms a cooldown.
- **Retries**: exponential backoff via `tenacity` for 5xx, 429, and a
  curated set of Meta error codes (1, 2, 4, 17, 32, 341, 368, 613, 80000,
  80004, 80014). Non-retryable errors are recorded in the manifest and
  (if they look like permission errors on optional objects) skipped; any
  other failure aborts the account's extraction.
- **Insights**: always async (`POST /{account}/insights`, poll report run,
  then paginate). This avoids the synchronous-insights row cap.
- **Nothing silently skipped**: every error is written to `manifest.errors`
  with context.

## Tests

```bash
pip install pytest
pytest -q
```

No network: tests mock `requests.Session`.
