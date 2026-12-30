"""Official Reddit OAuth 2.0 helpers (authorization_code, refresh_token, script fallback)."""

from __future__ import annotations

import base64
import secrets
import urllib.parse
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from .http import HttpTransport, UrllibTransport

AUTHORIZE_URL = "https://www.reddit.com/api/v1/authorize"
TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
DEFAULT_SCOPES: tuple[str, ...] = ("identity", "submit", "flair", "read")


class OAuthError(RuntimeError):
    """Raised when Reddit OAuth URL exchange, refresh, or callback fails."""


@dataclass(frozen=True)
class TokenResponse:
    access_token: str
    token_type: str = "bearer"
    expires_in: int = 3600
    scope: str = ""
    refresh_token: str | None = None

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> TokenResponse:
        if payload.get("error"):
            err = payload.get("error")
            desc = payload.get("error_description") or ""
            raise OAuthError(f"Reddit OAuth error '{err}': {desc}".strip(": "))
        token = str(payload.get("access_token") or "").strip()
        if not token:
            raise OAuthError("Reddit OAuth response did not include an access_token.")
        expires_raw = payload.get("expires_in", 3600)
        try:
            expires_in = int(expires_raw)
        except (TypeError, ValueError):
            expires_in = 3600
        refresh_raw = payload.get("refresh_token")
        return cls(
            access_token=token,
            token_type=str(payload.get("token_type") or "bearer"),
            expires_in=expires_in,
            scope=str(payload.get("scope") or ""),
            refresh_token=str(refresh_raw).strip() if refresh_raw else None,
        )


def _basic_auth_header(client_id: str, client_secret: str | None) -> str:
    secret = client_secret or ""
    raw = f"{client_id}:{secret}".encode()
    return "Basic " + base64.b64encode(raw).decode("ascii")


def build_authorization_url(
    *,
    client_id: str,
    redirect_uri: str,
    scopes: tuple[str, ...] = DEFAULT_SCOPES,
    state: str | None = None,
    duration: str = "permanent",
) -> tuple[str, str]:
    """Return (authorize_url, state) for Reddit's OAuth 2.0 consent flow."""
    if not client_id.strip():
        raise OAuthError("REDDIT_CLIENT_ID is required to build the authorization URL.")
    if duration not in {"temporary", "permanent"}:
        raise OAuthError(f"duration must be 'temporary' or 'permanent', got '{duration}'.")
    csrf_state = state or secrets.token_urlsafe(24)
    params = urllib.parse.urlencode(
        {
            "client_id": client_id.strip(),
            "response_type": "code",
            "state": csrf_state,
            "redirect_uri": redirect_uri.strip(),
            "duration": duration,
            "scope": " ".join(scopes),
        }
    )
    return f"{AUTHORIZE_URL}?{params}", csrf_state


def _request_token(
    *,
    client_id: str,
    client_secret: str | None,
    user_agent: str,
    form_data: dict[str, str],
    transport: HttpTransport | None = None,
) -> TokenResponse:
    tx = transport or UrllibTransport()
    headers = {
        "Authorization": _basic_auth_header(client_id.strip(), client_secret),
        "Content-Type": "application/x-www-form-urlencoded",
        "User-Agent": user_agent,
    }
    body = urllib.parse.urlencode(form_data).encode("utf-8")
    resp = tx.request("POST", TOKEN_URL, headers=headers, body=body, timeout=30.0)
    try:
        payload = resp.json()
    except ValueError as exc:
        raise OAuthError(
            f"Reddit token endpoint returned non-JSON HTTP {resp.status_code}: {resp.text[:240]}"
        ) from exc
    if resp.status_code != 200:
        err_detail = payload.get("message") or payload.get("error") or resp.text[:240]
        raise OAuthError(f"Reddit token request failed (HTTP {resp.status_code}): {err_detail}")
    if not isinstance(payload, dict):
        raise OAuthError("Reddit token endpoint returned unexpected JSON shape.")
    return TokenResponse.from_payload(payload)


def exchange_authorization_code(
    *,
    code: str,
    client_id: str,
    client_secret: str | None,
    redirect_uri: str,
    user_agent: str,
    transport: HttpTransport | None = None,
) -> TokenResponse:
    """Exchange a one-time OAuth 2.0 authorization code for access + refresh tokens."""
    cleaned_code = code.strip()
    if not cleaned_code:
        raise OAuthError("Authorization code cannot be empty.")
    return _request_token(
        client_id=client_id,
        client_secret=client_secret,
        user_agent=user_agent,
        form_data={
            "grant_type": "authorization_code",
            "code": cleaned_code,
            "redirect_uri": redirect_uri.strip(),
        },
        transport=transport,
    )


def refresh_access_token(
    *,
    refresh_token: str,
    client_id: str,
    client_secret: str | None,
    user_agent: str,
    transport: HttpTransport | None = None,
) -> TokenResponse:
    """Mint a fresh ~1-hour bearer access token using a permanent refresh token."""
    cleaned = refresh_token.strip()
    if not cleaned:
        raise OAuthError("REDDIT_REFRESH_TOKEN is required to refresh access tokens.")
    return _request_token(
        client_id=client_id,
        client_secret=client_secret,
        user_agent=user_agent,
        form_data={
            "grant_type": "refresh_token",
            "refresh_token": cleaned,
        },
        transport=transport,
    )


def password_grant_token(
    *,
    username: str,
    password: str,
    client_id: str,
    client_secret: str,
    user_agent: str,
    transport: HttpTransport | None = None,
) -> TokenResponse:
    """Optional script-app fallback grant (prefer authorization_code + refresh_token)."""
    if not (username and password and client_id and client_secret):
        raise OAuthError(
            "Password grant requires REDDIT_USERNAME, REDDIT_PASSWORD, "
            "REDDIT_CLIENT_ID, and REDDIT_CLIENT_SECRET."
        )
    return _request_token(
        client_id=client_id,
        client_secret=client_secret,
        user_agent=user_agent,
        form_data={
            "grant_type": "password",
            "username": username,
            "password": password,
        },
        transport=transport,
    )


def wait_for_oauth_callback(
    *,
    redirect_uri: str,
    expected_state: str,
    timeout_seconds: float = 180.0,
) -> str:
    """Run a temporary localhost HTTP server to receive Reddit's OAuth callback code."""
    parsed = urllib.parse.urlparse(redirect_uri)
    host = parsed.hostname or "localhost"
    port = parsed.port or 8765
    expected_path = parsed.path or "/callback"
    captured: dict[str, str | None] = {"code": None, "error": None}

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            req = urllib.parse.urlparse(self.path)
            if req.path != expected_path:
                self.send_response(404)
                self.end_headers()
                return
            query = urllib.parse.parse_qs(req.query)
            error = (query.get("error") or [None])[0]
            state = (query.get("state") or [None])[0]
            code = (query.get("code") or [None])[0]
            if error:
                captured["error"] = f"Reddit denied authorization: {error}"
                body = b"<h2>Authorization denied. You can close this tab.</h2>"
                status = 400
            elif state != expected_state:
                captured["error"] = "OAuth state mismatch (possible CSRF)."
                body = b"<h2>State mismatch. Please retry.</h2>"
                status = 400
            elif not code:
                captured["error"] = "Callback did not include an authorization code."
                body = b"<h2>Missing authorization code.</h2>"
                status = 400
            else:
                captured["code"] = code
                body = (
                    b"<h2>Reddit authorization complete!</h2>"
                    b"<p>You can close this tab and return to your terminal.</p>"
                )
                status = 200
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

    server = HTTPServer((host, port), CallbackHandler)
    server.timeout = timeout_seconds
    try:
        server.handle_request()
    finally:
        server.server_close()

    if captured["error"]:
        raise OAuthError(captured["error"])
    if not captured["code"]:
        raise OAuthError(f"Timed out waiting for OAuth callback on {redirect_uri}.")
    return captured["code"]
