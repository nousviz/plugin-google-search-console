"""
src/google_search_console_client.py — Google Search Console API client.

Slug-prefixed filename per appendix-gotchas.md G-1: every plugin's src/ ends up
on the same sys.path, and Python caches modules by bare name, so a file called
`client.py` here would collide with any sibling plugin's `client.py`.

WHY NOT google-api-python-client
--------------------------------
Plugins don't ship a runtime requirements.txt — runtime dependencies are
whatever the NousViz host's Python env already has (see the parent guide's
docs/01-getting-started.md). That env has `httpx` and `cryptography`
(apps/api/requirements.txt on core 0.9.5.x); it does not have `google-auth` or
`google-api-python-client`. Importing them would fail at module-load time and
the operator would see nothing but "plugin failed to load".

The service-account flow is small enough to do directly:

  1. Build a JWT asserting "I am <client_email> and I want <scope>".
  2. Sign it RS256 with the key's private_key (cryptography).
  3. POST it to the token endpoint as a `jwt-bearer` grant.
  4. Use the returned access token as a Bearer header for one hour.

Verified end-to-end against live Search Console properties on 2026-08-30.

API reference: https://developers.google.com/webmaster-tools/v1/searchanalytics/query
"""

from __future__ import annotations

import base64
import json
import time
import urllib.parse
from typing import Any

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

# Read-only scope. Never request the writable `webmasters` scope: this plugin
# only ever reads, and a narrower scope limits the blast radius of a leaked key.
SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"

API_ROOT = "https://searchconsole.googleapis.com/webmasters/v3"
DEFAULT_TOKEN_URI = "https://oauth2.googleapis.com/token"

# Google's hard ceiling on rows per searchAnalytics request.
MAX_ROW_LIMIT = 25000

# `scope` value for Google's AI figures, spelled as Google's reference and
# announcement spell it. (The discovery document lists the enum as
# GENERATIVE_AI; the API takes the lowercase forms for `type` and `dataState`
# too, which is what this plugin has always sent.) First day Google holds
# these figures for: asking for an earlier one returns nothing.
SCOPE_GENERATIVE_AI = "generativeAi"
GENERATIVE_AI_FIRST_DAY = "2026-05-18"

# sites.list marks a verified social profile ("platform property") with this
# siteUrl prefix and a `platformProperty` object: {platform, handle}.
PLATFORM_PREFIX = "sc-creator-profile:"

# Search Console finalises data ~2 days in arrears. Asking for anything more
# recent returns empty rows (with data_state="final"), so the sync never even
# asks — see LATEST_DATA_LAG_DAYS use in the sync script.
LATEST_DATA_LAG_DAYS = 2

_TOKEN_SKEW_SECONDS = 60          # refresh this long before actual expiry
_RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class GscError(RuntimeError):
    """Any failure talking to Google — auth, quota, permissions, transport.

    Carries `status` (HTTP status, or None for transport/parse failures) so
    callers can tell "your key is wrong" (401/403) from "Google is busy" (5xx)
    without re-parsing message text.
    """

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class GscCredentialError(GscError):
    """The service-account JSON is missing, malformed, or not a service account.

    Separate from GscError so the UI can say "fix your key" instead of
    "try again later".
    """


# ── Credential parsing ──────────────────────────────────────────────────────


REQUIRED_KEYS = ("client_email", "private_key")


def parse_service_account(raw: str | None) -> dict[str, Any]:
    """Parse the operator-supplied service-account JSON into a validated dict.

    The operator either drops a .json file into the field or pastes its
    contents, so accept both, and be explicit about every way it can be wrong —
    this is the single most likely place for someone to get stuck, and a vague
    error here costs them an afternoon.

    Never include the parsed content in an exception message: `private_key`
    would end up in a toast, a log line, or a job_runs row.
    """
    if not raw or not raw.strip():
        raise GscCredentialError(
            "No service account key saved. Paste the JSON key file into the "
            "'Service account JSON key' field on the Settings tab."
        )

    text = raw.strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise GscCredentialError(
            "The service account key isn't valid JSON "
            f"(parse failed at line {exc.lineno}, column {exc.colno}). Paste the "
            "whole downloaded file, including the outer { } braces."
        ) from None

    if not isinstance(data, dict):
        raise GscCredentialError(
            "The service account key must be a JSON object. Paste the file "
            "Google gave you, not a fragment of it."
        )

    if data.get("type") == "authorized_user" or "refresh_token" in data:
        raise GscCredentialError(
            "That's an OAuth client credential (gcloud user credentials), not a "
            "service account key. In Google Cloud go to IAM & Admin → Service "
            "Accounts → your account → Keys → Add key → JSON."
        )

    if "installed" in data or "web" in data:
        raise GscCredentialError(
            "That's an OAuth client_secret file, not a service account key. In "
            "Google Cloud go to IAM & Admin → Service Accounts → your account → "
            "Keys → Add key → JSON."
        )

    missing = [k for k in REQUIRED_KEYS if not data.get(k)]
    if missing:
        raise GscCredentialError(
            f"The service account key is missing: {', '.join(missing)}. "
            "It should be the complete JSON file downloaded from Google Cloud."
        )

    # Fail here rather than at signing time — "your key is malformed" is a much
    # better message than a cryptography backend error three calls deeper.
    try:
        key = serialization.load_pem_private_key(
            data["private_key"].encode("utf-8"), password=None
        )
    except Exception:
        raise GscCredentialError(
            "The private_key inside the service account JSON couldn't be read. "
            "This usually means the file was edited or the newlines were "
            "mangled by copy-paste — re-download the key from Google Cloud."
        ) from None

    if not isinstance(key, rsa.RSAPrivateKey):
        raise GscCredentialError(
            "The service account key isn't an RSA key. Google Cloud service "
            "account JSON keys are RSA; re-download the key."
        )

    data.setdefault("token_uri", DEFAULT_TOKEN_URI)
    return data


def describe_service_account(sa: dict[str, Any]) -> dict[str, Any]:
    """Non-sensitive summary safe to show an operator or write to job_runs."""
    return {
        "client_email": sa.get("client_email"),
        "project_id": sa.get("project_id"),
        "private_key_id": sa.get("private_key_id"),
    }


# ── Client ──────────────────────────────────────────────────────────────────


class GscClient:
    """Minimal Search Console client. One instance per sync run.

    Holds the access token in memory for its (one hour) lifetime and refreshes
    on demand. Not thread-safe — the sync is single-threaded on purpose, since
    Search Console's per-property quota is the binding constraint anyway.
    """

    def __init__(
        self,
        service_account: dict[str, Any],
        *,
        subject: str | None = None,
        timeout: float = 90.0,
        max_retries: int = 4,
    ) -> None:
        # `subject` is the Google Workspace user to impersonate (domain-wide
        # delegation). When set, the service account acts as that user and sees
        # every Search Console property they can see, instead of only the ones
        # it was individually granted. Requires a Workspace admin to authorise
        # this key's client_id + scope; see GscCredentialError below.
        self._sa = service_account
        self._subject = (subject or "").strip() or None
        self._timeout = timeout
        self._max_retries = max_retries
        self._token: str | None = None
        self._token_expires_at: float = 0.0
        self._client = httpx.Client(timeout=timeout)

    # -- lifecycle -----------------------------------------------------------

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "GscClient":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    # -- auth ----------------------------------------------------------------

    @staticmethod
    def _b64url(raw: bytes) -> bytes:
        return base64.urlsafe_b64encode(raw).rstrip(b"=")

    def _build_assertion(self) -> str:
        now = int(time.time())
        header = {
            "alg": "RS256",
            "typ": "JWT",
            "kid": self._sa.get("private_key_id", ""),
        }
        claims = {
            "iss": self._sa["client_email"],
            "scope": SCOPE,
            "aud": self._sa["token_uri"],
            "iat": now,
            # Google rejects assertions with a lifetime over one hour.
            "exp": now + 3600,
        }
        if self._subject:
            # This one claim is the entirety of domain-wide delegation: "issue
            # me a token as this user". Google checks the Workspace admin's
            # authorisation list for (client_id, scope) before honouring it.
            claims["sub"] = self._subject
        signing_input = b".".join(
            self._b64url(json.dumps(part, separators=(",", ":")).encode("utf-8"))
            for part in (header, claims)
        )
        private_key = serialization.load_pem_private_key(
            self._sa["private_key"].encode("utf-8"), password=None
        )
        signature = private_key.sign(
            signing_input, padding.PKCS1v15(), hashes.SHA256()
        )
        return (signing_input + b"." + self._b64url(signature)).decode("ascii")

    def _access_token(self) -> str:
        if self._token and time.time() < self._token_expires_at - _TOKEN_SKEW_SECONDS:
            return self._token

        try:
            response = self._client.post(
                self._sa["token_uri"],
                data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": self._build_assertion(),
                },
            )
        except httpx.HTTPError as exc:
            raise GscError(
                f"Couldn't reach Google's token endpoint: {exc.__class__.__name__}"
            ) from None

        if response.status_code != 200:
            raise GscCredentialError(
                self._token_error_message(response),
                status=response.status_code,
            )

        payload = response.json()
        self._token = payload["access_token"]
        self._token_expires_at = time.time() + int(payload.get("expires_in", 3600))
        return self._token

    def _token_error_message(self, response: httpx.Response) -> str:
        """Turn Google's token-endpoint errors into something actionable.

        `unauthorized_client` in particular is worse than useless on its own —
        it's what Google returns when a Workspace admin hasn't authorised this
        key for delegation, and nothing in the text says so. Since an operator
        hitting it needs two exact values pasted into a specific admin screen,
        put them in the message rather than making them find the docs.
        """
        try:
            body = response.json()
        except ValueError:
            body = {}
        code = body.get("error") if isinstance(body, dict) else None

        if self._subject and code == "unauthorized_client":
            return (
                f"Google won't let this key act as {self._subject}. Domain-wide "
                "delegation hasn't been authorised for it yet. In Google Workspace "
                "Admin → Security → Access and data control → API controls → "
                "Domain-wide delegation → Add new, enter:\n"
                f"  Client ID:    {self._sa.get('client_id', '(client_id from your key file)')}\n"
                f"  OAuth scopes: {SCOPE}\n"
                "Use the numeric Client ID, not the service account's email address. "
                "Changes can take a few minutes to take effect. To sync without "
                "delegation, clear the 'Impersonate user' field."
            )

        if self._subject and code == "invalid_grant":
            return (
                f"Google accepted the key but rejected impersonating "
                f"{self._subject}. Usually that address doesn't exist in the "
                "Workspace domain this key is authorised for, or it's a consumer "
                "Gmail account — domain-wide delegation only works within a "
                "Google Workspace domain. Check the address, or clear the "
                "'Impersonate user' field to sync without delegation."
            )

        return (
            "Google rejected the service account key: "
            f"{self._describe_error(response)}. Check that the Search Console "
            "API is enabled for the key's project and that the key hasn't been "
            "revoked."
        )

    @staticmethod
    def _describe_error(response: httpx.Response) -> str:
        """Pull Google's own error text out of a failed response.

        Google returns either {"error": {"message": ...}} (API errors) or
        {"error": "...", "error_description": "..."} (OAuth errors). Fall back
        to a truncated body so an HTML error page doesn't flood a toast.
        """
        try:
            body = response.json()
        except ValueError:
            return f"HTTP {response.status_code}: {response.text[:200]}"

        if isinstance(body, dict):
            error = body.get("error")
            if isinstance(error, dict) and error.get("message"):
                return f"HTTP {response.status_code}: {error['message']}"
            if isinstance(error, str):
                detail = body.get("error_description") or error
                return f"HTTP {response.status_code}: {detail}"
        return f"HTTP {response.status_code}"

    # -- transport -----------------------------------------------------------

    def _request(self, method: str, url: str, *, json_body: dict | None = None) -> Any:
        """One authenticated request, with backoff on quota and transient errors.

        Retries only 429/5xx — a 401 or 403 means the key or the property
        permission is wrong, and retrying that just delays the real message.
        """
        last_error: str = "unknown error"

        for attempt in range(self._max_retries):
            headers = {"Authorization": f"Bearer {self._access_token()}"}
            try:
                response = self._client.request(
                    method, url, headers=headers, json=json_body
                )
            except httpx.HTTPError as exc:
                last_error = f"{exc.__class__.__name__}: {exc}"
                time.sleep(min(2 ** attempt, 30))
                continue

            if response.status_code == 200:
                return response.json()

            if response.status_code in _RETRYABLE_STATUS:
                last_error = self._describe_error(response)
                # Honour Retry-After when Google sends one; otherwise back off
                # exponentially. Capped so a long sync can still be cancelled
                # in reasonable time.
                retry_after = response.headers.get("Retry-After")
                delay = min(2 ** attempt, 30)
                if retry_after and retry_after.isdigit():
                    delay = min(int(retry_after), 60)
                time.sleep(delay)
                continue

            if response.status_code in (401, 403):
                raise GscError(
                    f"Google denied the request ({self._describe_error(response)}). "
                    "Confirm the service account's client_email has been added as "
                    "a user on this property in Search Console.",
                    status=response.status_code,
                )

            raise GscError(
                f"Search Console API error: {self._describe_error(response)}",
                status=response.status_code,
            )

        raise GscError(
            f"Search Console API unreachable after {self._max_retries} attempts: "
            f"{last_error}"
        )

    # -- endpoints -----------------------------------------------------------

    def list_sites(self) -> list[dict[str, Any]]:
        """Every property this service account can read.

        Returns entries shaped {siteUrl, permissionLevel}, plus, for a social
        profile, {platformProperty: {platform, handle}}. Properties with
        permissionLevel 'siteUnverifiedUser' are dropped — they appear in the
        list but every data query against them fails.
        """
        payload = self._request("GET", f"{API_ROOT}/sites")
        entries = payload.get("siteEntry") or []
        return [
            entry
            for entry in entries
            if isinstance(entry, dict)
            and entry.get("siteUrl")
            and entry.get("permissionLevel") != "siteUnverifiedUser"
        ]

    def query_search_analytics(
        self,
        site_url: str,
        *,
        start_date: str,
        end_date: str,
        dimensions: list[str],
        row_limit: int = MAX_ROW_LIMIT,
        start_row: int = 0,
        data_state: str = "final",
        search_type: str | None = None,
        scope: str | None = None,
    ) -> list[dict[str, Any]]:
        """One page of Search Analytics rows.

        `scope` maps to the request body's `scope` field (added to the API
        2026-12-09). None means Google's default, "overall", which includes
        AI results. SCOPE_GENERATIVE_AI asks for AI Overviews, AI Mode and
        Discover's AI features only: those rows carry clicks, impressions and
        ctr, and no `position`. Google accepts it with type web,
        webMultimodal or discover.

        `search_type` maps to the request body's `type` field; None means
        Google's default ("web"). "webMultimodal" (Google Lens, Circle to
        Search, image uploads — added to the API 2026-11-16) is the only other
        value this plugin uses.

        Rows come back clicks-descending, which is what makes `row_limit` a
        sane cap rather than an arbitrary truncation: the rows you lose are the
        ones with the fewest clicks.

        Pass `dimensions=[]` for whole-property totals. Verified 2026-08-30:
        that returns exactly one row and — unlike every dimensioned response —
        it has **no `keys` field at all**, so the sanity filter below must only
        require `keys` when dimensions were actually requested.

        site_url must be percent-encoded into the path — both "sc-domain:x.com"
        and "https://x.com/" contain characters that would otherwise split the
        path segment.
        """
        encoded = urllib.parse.quote(site_url, safe="")
        url = f"{API_ROOT}/sites/{encoded}/searchAnalytics/query"
        body: dict[str, Any] = {
            "startDate": start_date,
            "endDate": end_date,
            "dimensions": dimensions,
            "rowLimit": min(row_limit, MAX_ROW_LIMIT),
            "startRow": start_row,
        }
        if data_state and data_state != "final":
            body["dataState"] = data_state
        if search_type:
            body["type"] = search_type
        if scope:
            body["scope"] = scope

        payload = self._request("POST", url, json_body=body)
        rows = [row for row in (payload.get("rows") or []) if isinstance(row, dict)]
        if dimensions:
            return [row for row in rows if row.get("keys")]
        return rows
