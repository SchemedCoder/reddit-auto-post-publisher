"""Offline unit tests for reddit_publisher.oauth."""

from __future__ import annotations

import json
import urllib.parse

import pytest

from reddit_publisher.http import HttpResponse
from reddit_publisher.oauth import (
    OAuthError,
    build_authorization_url,
    exchange_authorization_code,
    refresh_access_token,
)


class StubTransport:
    def __init__(self, response: HttpResponse) -> None:
        self.response = response
        self.last_call: tuple[str, str, dict[str, str], bytes] | None = None

    def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
        timeout: float = 30.0,
    ) -> HttpResponse:
        self.last_call = (method, url, dict(headers or {}), body or b"")
        return self.response


def test_build_authorization_url() -> None:
    url, state = build_authorization_url(
        client_id="cid123",
        redirect_uri="http://localhost:8765/callback",
        state="fixed-state",
    )
    parsed = urllib.parse.urlparse(url)
    qs = urllib.parse.parse_qs(parsed.query)
    assert parsed.netloc == "www.reddit.com"
    assert qs["client_id"] == ["cid123"]
    assert qs["state"] == ["fixed-state"]
    assert qs["duration"] == ["permanent"]
    assert "submit" in qs["scope"][0]
    assert state == "fixed-state"


def test_exchange_authorization_code_success() -> None:
    tx = StubTransport(
        HttpResponse(
            status_code=200,
            headers={},
            body=json.dumps(
                {
                    "access_token": "tok_abc",
                    "token_type": "bearer",
                    "expires_in": 3600,
                    "scope": "identity submit flair read",
                    "refresh_token": "ref_xyz",
                }
            ).encode(),
        )
    )
    tokens = exchange_authorization_code(
        code="code123",
        client_id="cid",
        client_secret="sec",
        redirect_uri="http://localhost:8765/callback",
        user_agent="python:test:v1 (by /u/LectureCreative6684)",
        transport=tx,
    )
    assert tokens.access_token == "tok_abc"
    assert tokens.refresh_token == "ref_xyz"
    assert tx.last_call is not None
    assert tx.last_call[2]["Authorization"].startswith("Basic ")


def test_refresh_access_token_error_payload() -> None:
    tx = StubTransport(
        HttpResponse(
            status_code=200,
            headers={},
            body=json.dumps({"error": "invalid_grant"}).encode(),
        )
    )
    with pytest.raises(OAuthError, match="invalid_grant"):
        refresh_access_token(
            refresh_token="bad_ref",
            client_id="cid",
            client_secret="sec",
            user_agent="python:test:v1 (by /u/LectureCreative6684)",
            transport=tx,
        )
