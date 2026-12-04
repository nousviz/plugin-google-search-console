"""
src/google_search_console_setup.py — how far a new install has got with
connecting its data (v0.16.0).

The Overview shows a five-step guide until data is flowing. This module says
which steps are done, from what the plugin itself can see:

    1. key        a key was created in Google Cloud   (seen only through 2)
    2. saved      a readable key is saved in Settings
    3. access     the key can read at least one website
    4. chosen     at least one website is switched on
    5. synced     at least one day of data is stored

Once a day is stored the guide is done and the saved key is not read at all,
so an install that is already running pays nothing for this.

The service account's address (`client_email`) is returned so the page can
show what to paste into Search Console. It is an identity, not a secret; the
private key never leaves this process.

Reference: PLAN.md "v0.16.0".
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from google_search_console_client import GscCredentialError
from google_search_console_store import load_config

STEPS = ("key", "saved", "access", "chosen", "synced")


def setup_block(cur: Any) -> dict[str, Any]:
    """Which of the five steps are done, and what the page needs to say so."""
    cur.execute(
        """
        SELECT (SELECT COUNT(*) FROM gsc_sites)               AS found,
               (SELECT COUNT(*) FROM gsc_sites WHERE enabled) AS chosen,
               EXISTS (SELECT 1 FROM gsc_daily)               AS stored
        """
    )
    row = cur.fetchone() or {}
    found, chosen, stored = int(row.get("found") or 0), int(row.get("chosen") or 0), bool(row.get("stored"))

    out: dict[str, Any] = {
        "done": stored and chosen > 0,
        "websites_found": found, "websites_chosen": chosen, "data_stored": stored,
        "key_saved": None, "key_problem": None, "account": None, "acting_as": None,
    }
    if out["done"]:
        out["steps"] = {step: True for step in STEPS}
        return out

    try:
        config = load_config()
    except GscCredentialError as exc:
        # The message is written for the person at the keyboard and never
        # contains the key (see parse_service_account).
        nothing_saved = str(exc).startswith("No service account key saved")
        out.update({"key_saved": False, "key_problem": None if nothing_saved else str(exc)})
    except Exception:  # noqa: BLE001
        # The key could not be looked up at all. The guide must never take
        # the Overview down with it: leave the key's state unknown.
        pass
    else:
        out.update({
            "key_saved": True,
            "account": config.service_account.get("client_email"),
            "acting_as": config.impersonate_email,
        })

    # Unknown counts as saved only when websites have been found, which
    # took a working key.
    saved = bool(out["key_saved"]) or (out["key_saved"] is None and found > 0)
    out["steps"] = {
        "key": saved,
        "saved": saved,
        # Websites found by an earlier key still count as found: they are in
        # the table, and the Properties tab lists them.
        "access": found > 0,
        "chosen": chosen > 0,
        "synced": stored,
    }
    return out
