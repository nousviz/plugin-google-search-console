#!/usr/bin/env python3
"""Connect your data: which of the five setup steps are done (v0.16.0).

Uses the same stand-ins as tests/test_history.py (no NousViz, no Google).
The key is generated here on every run; it opens nothing.

Against a throwaway Postgres (skipped unless GSC_TEST_DSN is set). Every
site, address and figure is invented.

USAGE
-----
    GSC_TEST_DSN=postgresql://postgres@127.0.0.1:5432/gsc_test python tests/test_setup.py

The database named in GSC_TEST_DSN is wiped. Never point it at a real install.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_history as th  # noqa: E402  (installs the SDK stand-ins on import)
import google_search_console_overview as ov  # noqa: E402
import google_search_console_setup as setup  # noqa: E402
import google_search_console_store as store  # noqa: E402

check, sql = th.check, th.sql
A, B = th.A, th.B
ADDRESS = "reader@invented-project.iam.gserviceaccount.com"
SAVED: dict[str, str | None] = {"key": None}
READS = {"n": 0}


def read_key(_slug: str, _name: str) -> str | None:
    READS["n"] += 1
    return SAVED["key"]


def made_up_key() -> str:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    pem = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    return json.dumps({"type": "service_account", "client_email": ADDRESS, "private_key": pem})


def block() -> dict:
    with th.get_pg_conn() as conn:
        return setup.setup_block(th.DictCursor(conn.cursor()))


def database_checks() -> None:
    th.reset_database()
    store.get_credential = read_key

    print("nothing connected")
    s = block()
    check("no key: nothing is ticked, and no problem is reported for an empty field",
          s["done"] is False and s["key_saved"] is False and s["key_problem"] is None
          and not any(s["steps"].values()), str(s["steps"]))
    check("the steps are the five, in order", list(s["steps"]) == list(setup.STEPS) == ["key", "saved", "access", "chosen", "synced"])

    print("\na key that cannot be read")
    SAVED["key"] = '{"installed": {"client_id": "x"}}'
    s = block()
    check("the wrong kind of file: not saved, and the reason is passed on in words",
          s["key_saved"] is False and "not a service account key" in (s["key_problem"] or "") and s["account"] is None,
          str(s["key_problem"]))

    print("\na key is saved")
    SAVED["key"] = made_up_key()
    s = block()
    check("steps 1 and 2 ticked, and the address to paste is given",
          s["steps"] == {"key": True, "saved": True, "access": False, "chosen": False, "synced": False}
          and s["account"] == ADDRESS and s["acting_as"] is None, str(s["steps"]))
    check("the private key is nowhere in what goes to the page", "PRIVATE KEY" not in json.dumps(s))
    th.SETTINGS["impersonate_email"] = " owner@invented.test "
    check("acting as a Workspace user is said", block()["acting_as"] == "owner@invented.test")
    th.SETTINGS.pop("impersonate_email")

    def broken(_slug: str, _name: str) -> str | None:
        raise RuntimeError("the credential store did not answer")

    store.get_credential = broken
    s = block()
    check("the key cannot be looked up at all: the guide still answers, with nothing ticked",
          s["key_saved"] is None and s["account"] is None and not any(s["steps"].values()), str(s["steps"]))
    store.get_credential = read_key

    print("\nwebsites found, chosen, synced")
    for site in (A, B):
        sql("INSERT INTO gsc_sites (site_url, site_type, enabled) VALUES (%s, 'domain', false)", (site,))
    s = block()
    check("found but none switched on: step 3 ticked, step 4 not",
          (s["steps"]["access"], s["steps"]["chosen"], s["websites_found"], s["websites_chosen"]) == (True, False, 2, 0))
    sql("UPDATE gsc_sites SET enabled = true WHERE site_url = %s", (A,))
    s = block()
    check("one switched on: step 4 ticked, the sync still to run",
          (s["steps"]["chosen"], s["steps"]["synced"], s["websites_chosen"], s["done"]) == (True, False, 1, False))
    whole = ov.build_overview(None, 28, today=th.TODAY)
    check("the Overview carries the guide even with nothing stored",
          whole["empty"] is True and whole["setup"]["steps"]["chosen"] is True and whole["setup"]["done"] is False)

    sql("INSERT INTO gsc_daily (site_url, date, clicks, impressions, ctr, position) VALUES (%s, %s, 1, 10, 0, 5)", (A, th.LATEST))
    before = READS["n"]
    s = block()
    check("a day stored: every step ticked and the guide is done",
          s["done"] is True and all(s["steps"].values()) and s["data_stored"] is True, str(s["steps"]))
    check("and the saved key is not read once it is done", READS["n"] == before and s["account"] is None)
    sql("UPDATE gsc_sites SET enabled = false")
    check("data stored but every website switched off: step 4 is open again",
          block()["done"] is False and block()["steps"]["chosen"] is False and block()["steps"]["synced"] is True)


def main() -> int:
    if th.DSN:
        database_checks()
    else:
        print("GSC_TEST_DSN not set: database checks skipped")
    print()
    if th.failures:
        print(f"{th.failures} problem(s)")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
