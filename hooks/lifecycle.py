"""
hooks/lifecycle.py — lifecycle hooks for google-search-console.

Hooks run in their own jobs-worker subprocess with the credential broker
available, so they can talk to Google — unlike a plain API route, they aren't
sharing the API process or its request deadline.

The interesting one is `on_credentials_saved`: it turns "I saved a key" into
"here are your properties" without the operator having to know that a discovery
step exists.

Reference: nousviz-plugin-authoring docs/06-sync-and-jobs.md
"""

from __future__ import annotations

import sys
from pathlib import Path

# src/ holds the slug-prefixed shared modules. The hook runner puts the plugin
# root on sys.path, not src/, so add it before importing from it.
_PLUGIN_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_PLUGIN_ROOT / "src"))

# SDK imports stay bare — never wrapped in try/except ImportError. A real
# import failure must surface in /system/logs?source=hook_runner with a stack,
# not be demoted into a None-shaped crash later.
from nousviz_sdk.hooks import HookContext, HookResult

from google_search_console_client import GscError
from google_search_console_store import (
    GscCredentialError,
    discover_properties,
    load_config,
)


def on_credentials_saved(ctx: HookContext) -> HookResult:
    """Verify the key and populate the Properties tab immediately after Save.

    A failure here doesn't undo the save — the operator may have saved a
    partial config on purpose. Report what's wrong and let them fix it.
    """
    try:
        config = load_config()
    except GscCredentialError as exc:
        return HookResult(ok=False, message=str(exc))

    try:
        with config.client() as client:
            discovery = discover_properties(client)
    except GscError as exc:
        return HookResult(ok=False, message=str(exc))

    account = config.service_account.get("client_email", "the service account")
    total = discovery["total"]

    if total == 0:
        return HookResult(
            ok=False,
            message=(
                f"The key works, but {account} can't see any Search Console "
                "properties yet. Add that address as a user on each property "
                "(Search Console → Settings → Users and permissions), then click "
                "Refresh properties."
            ),
            data={"client_email": account, "properties": 0},
        )

    return HookResult(
        ok=True,
        message=(
            f"Connected — {total} propert{'y' if total == 1 else 'ies'} found. "
            "Review them on the Properties tab, then click Run sync."
        ),
        data={
            "client_email": account,
            "properties": total,
            "new": discovery["new"],
        },
    )


def on_first_run_success(ctx: HookContext) -> HookResult:
    """Fires once, after the first successful sync. Non-fatal by definition —
    the sync already succeeded."""
    return HookResult(
        ok=True,
        message=(
            "First sync complete. The Overview tab has your headline numbers; "
            "the Explorer tab lets you dig into queries and pages. Data refreshes "
            "nightly at 03:40 UTC."
        ),
    )
