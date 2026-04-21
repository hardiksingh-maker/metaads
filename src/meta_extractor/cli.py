"""CLI entry point."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

import click

from .config import Settings
from .logger import get_logger
from .orchestrator import run as run_extraction


@click.group()
@click.option("-v", "--verbose", count=True, help="Increase log verbosity (-v, -vv).")
@click.pass_context
def main(ctx: click.Context, verbose: int) -> None:
    """Meta Marketing API extraction agent."""
    level = logging.WARNING - verbose * 10
    logging.basicConfig(level=max(level, logging.DEBUG))
    get_logger(level=max(level, logging.DEBUG))
    ctx.ensure_object(dict)


@main.command("run")
@click.option("--env-file", default=".env", show_default=True, help="Path to .env.")
@click.option("--business-id", default=None, help="Override META_BUSINESS_ID.")
@click.option(
    "--ad-account",
    "ad_accounts",
    multiple=True,
    help="Ad account id (without act_ prefix). Repeatable.",
)
@click.option("--since", default=None, help="Insights start date (YYYY-MM-DD).")
@click.option("--until", default=None, help="Insights end date (YYYY-MM-DD).")
@click.option("--output-dir", default=None, help="Override META_OUTPUT_DIR.")
@click.option("--run-id", default=None, help="Reuse a specific run id.")
def cmd_run(
    env_file: str,
    business_id: str | None,
    ad_accounts: tuple[str, ...],
    since: str | None,
    until: str | None,
    output_dir: str | None,
    run_id: str | None,
) -> None:
    """Extract everything we can for the configured Business / Ad Accounts."""
    settings = Settings.from_env(env_file=env_file)
    if business_id:
        settings.business_id = business_id
    if ad_accounts:
        settings.ad_account_ids = list(ad_accounts)
    if since:
        settings.insights_since = since
    if until:
        settings.insights_until = until
    if output_dir:
        settings.output_dir = Path(output_dir)

    try:
        path = run_extraction(settings, run_id=run_id)
    except Exception as e:  # noqa: BLE001 - top-level boundary
        logging.getLogger("meta_extractor").exception("extraction failed: %s", e)
        sys.exit(1)
    click.echo(str(path))


@main.command("check")
@click.option("--env-file", default=".env", show_default=True)
def cmd_check(env_file: str) -> None:
    """Validate credentials by calling /me."""
    from .client import GraphClient
    from .logger import ApiCallLog

    settings = Settings.from_env(env_file=env_file)
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    with ApiCallLog(settings.log_dir / "check.api.jsonl") as api_log:
        client = GraphClient(settings, api_log)
        body = client.get("/me", fields="id,name")
    click.echo(f"ok: {body}")


if __name__ == "__main__":  # pragma: no cover
    main()
