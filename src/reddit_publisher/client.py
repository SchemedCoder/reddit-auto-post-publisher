"""Official Reddit OAuth Data API client (https://oauth.reddit.com)."""

from __future__ import annotations

import urllib.parse
from dataclasses import dataclass
from typing import Any

from .config import RedditConfig, normalize_subreddit
from .http import HttpResponse, HttpTransport, UrllibTransport
from .oauth import OAuthError, password_grant_token, refresh_access_token

OAUTH_API_BASE = "https://oauth.reddit.com"
MAX_TITLE_CHARS = 300
MAX_SELF_TEXT_CHARS = 40_000


class RedditApiError(RuntimeError):
    """Raised when a Reddit API call returns HTTP errors or logical json.errors."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        errors: list[list[str]] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.errors = errors or []


@dataclass(frozen=True)
class RateLimitState:
    used: float | None = None
    remaining: float | None = None
    reset_seconds: float | None = None

    @classmethod
    def from_response(cls, resp: HttpResponse) -> RateLimitState:
        def _flt(name: str) -> float | None:
            raw = resp.header(name)
            if raw is None:
                return None
            try:
                return float(raw)
            except ValueError:
                return None

        return cls(
            used=_flt("X-Ratelimit-Used"),
            remaining=_flt("X-Ratelimit-Remaining"),
            reset_seconds=_flt("X-Ratelimit-Reset"),
        )


@dataclass(frozen=True)
class RedditUser:
    username: str
    user_id: str
    link_karma: int
    comment_karma: int
    created_utc: float | None = None

    @property
    def profile_url(self) -> str:
        return f"https://www.reddit.com/user/{self.username}/"


@dataclass(frozen=True)
class SubmissionResult:
    post_id: str
    fullname: str
    url: str
    permalink: str
    subreddit: str
    title: str


@dataclass(frozen=True)
class FlairOption:
    id: str
    text: str
    mod_only: bool = False


class RedditClient:
    """Thin stdlib client for Reddit's official OAuth 2.0 Data API."""

    def __init__(self, config: RedditConfig, transport: HttpTransport | None = None) -> None:
        self.config = config
        self.transport: HttpTransport = transport or UrllibTransport()
        self._access_token: str | None = config.access_token
        self.last_rate_limit: RateLimitState = RateLimitState()

    def _mint_access_token(self) -> str:
        if self.config.can_refresh:
            token = refresh_access_token(
                refresh_token=self.config.refresh_token or "",
                client_id=self.config.client_id or "",
                client_secret=self.config.client_secret,
                user_agent=self.config.user_agent,
                transport=self.transport,
            )
            self._access_token = token.access_token
            return token.access_token
        if self.config.can_password_grant:
            token = password_grant_token(
                username=self.config.username,
                password=self.config.password or "",
                client_id=self.config.client_id or "",
                client_secret=self.config.client_secret or "",
                user_agent=self.config.user_agent,
                transport=self.transport,
            )
            self._access_token = token.access_token
            return token.access_token
        raise RedditApiError(
            "No valid Reddit OAuth credentials available. Set REDDIT_REFRESH_TOKEN + "
            "REDDIT_CLIENT_ID (recommended) or REDDIT_ACCESS_TOKEN. Note: new Reddit Data API "
            "apps require approval under Reddit's Responsible Builder Policy."
        )

    def _ensure_token(self) -> str:
        if self._access_token:
            return self._access_token
        return self._mint_access_token()

    def _request(
        self,
        method: str,
        path: str,
        *,
        form_data: dict[str, str] | None = None,
        params: dict[str, str] | None = None,
        retry_on_401: bool = True,
    ) -> Any:
        token = self._ensure_token()
        url = f"{OAUTH_API_BASE}{path}"
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"
        headers = {
            "Authorization": f"Bearer {token}",
            "User-Agent": self.config.user_agent,
            "Accept": "application/json",
        }
        body: bytes | None = None
        if form_data is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
            body = urllib.parse.urlencode(form_data).encode("utf-8")

        resp = self.transport.request(method, url, headers=headers, body=body, timeout=30.0)
        self.last_rate_limit = RateLimitState.from_response(resp)

        if resp.status_code == 401 and retry_on_401 and (
            self.config.can_refresh or self.config.can_password_grant
        ):
            try:
                self._mint_access_token()
            except OAuthError as exc:
                raise RedditApiError(
                    f"Reddit returned HTTP 401 and token refresh failed: {exc}",
                    status_code=401,
                ) from exc
            return self._request(
                method,
                path,
                form_data=form_data,
                params=params,
                retry_on_401=False,
            )

        if resp.status_code == 429:
            reset = self.last_rate_limit.reset_seconds
            hint = f" Retry after ~{int(reset)}s." if reset is not None else ""
            raise RedditApiError(
                f"Reddit API rate limit hit (HTTP 429).{hint}",
                status_code=429,
            )

        if resp.status_code == 403:
            raise RedditApiError(
                f"Reddit API forbidden (HTTP 403) on {path}. Verify OAuth scopes "
                "(identity, submit, flair, read), app approval status, and target subreddit "
                f"posting permissions. Response: {resp.text[:240]}",
                status_code=403,
            )

        if resp.status_code >= 400:
            raise RedditApiError(
                f"Reddit API error (HTTP {resp.status_code}) on {path}: {resp.text[:280]}",
                status_code=resp.status_code,
            )

        try:
            payload = resp.json()
        except ValueError as exc:
            raise RedditApiError(
                f"Reddit API returned non-JSON response on {path}: {resp.text[:200]}",
                status_code=resp.status_code,
            ) from exc

        # Reddit /api/submit and /api/comment return HTTP 200 with logical errors inside json.errors
        if isinstance(payload, dict) and isinstance(payload.get("json"), dict):
            errors = payload["json"].get("errors") or []
            if errors:
                formatted = "; ".join(
                    ": ".join(str(part) for part in err if part) for err in errors
                )
                raise RedditApiError(
                    f"Reddit rejected request on {path}: {formatted}",
                    status_code=resp.status_code,
                    errors=errors,
                )
        return payload

    def whoami(self) -> RedditUser:
        payload = self._request("GET", "/api/v1/me", params={"raw_json": "1"})
        if not isinstance(payload, dict) or not payload.get("name"):
            raise RedditApiError("Unexpected response from /api/v1/me.")
        return RedditUser(
            username=str(payload["name"]),
            user_id=str(payload.get("id") or ""),
            link_karma=int(payload.get("link_karma") or 0),
            comment_karma=int(payload.get("comment_karma") or 0),
            created_utc=float(payload["created_utc"]) if payload.get("created_utc") else None,
        )

    def list_link_flairs(self, subreddit: str) -> list[FlairOption]:
        target = normalize_subreddit(subreddit, default_username=self.config.username)
        payload = self._request(
            "GET",
            f"/r/{target}/api/link_flair_v2",
            params={"raw_json": "1"},
        )
        if not isinstance(payload, list):
            return []
        options: list[FlairOption] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            flair_id = str(item.get("id") or "").strip()
            text = str(item.get("text") or "").strip()
            if flair_id:
                options.append(
                    FlairOption(
                        id=flair_id,
                        text=text,
                        mod_only=bool(item.get("mod_only")),
                    )
                )
        return options

    def submit_post(
        self,
        *,
        subreddit: str,
        title: str,
        text: str | None = None,
        url: str | None = None,
        kind: str = "self",
        flair_id: str | None = None,
        flair_text: str | None = None,
        sendreplies: bool = True,
        resubmit: bool = False,
        nsfw: bool = False,
        spoiler: bool = False,
    ) -> SubmissionResult:
        """Create a self-post or link post via POST /api/submit."""
        target = normalize_subreddit(subreddit, default_username=self.config.username)
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("Reddit post title cannot be empty.")
        if len(clean_title) > MAX_TITLE_CHARS:
            raise ValueError(
                f"Reddit post title exceeds {MAX_TITLE_CHARS} chars ({len(clean_title)})."
            )
        if kind not in {"self", "link"}:
            raise ValueError(f"Unsupported post kind '{kind}'. Expected 'self' or 'link'.")

        form: dict[str, str] = {
            "api_type": "json",
            "sr": target,
            "kind": kind,
            "title": clean_title,
            "sendreplies": "true" if sendreplies else "false",
            "resubmit": "true" if resubmit else "false",
            "nsfw": "true" if nsfw else "false",
            "spoiler": "true" if spoiler else "false",
            "raw_json": "1",
        }
        if kind == "self":
            body = (text or "").strip()
            if not body:
                raise ValueError("Self-post body text cannot be empty.")
            if len(body) > MAX_SELF_TEXT_CHARS:
                raise ValueError(
                    f"Reddit self-post body exceeds {MAX_SELF_TEXT_CHARS} chars ({len(body)})."
                )
            form["text"] = body
        else:
            clean_url = (url or "").strip()
            if not clean_url.startswith(("http://", "https://")):
                raise ValueError("Link post URL must start with http:// or https://.")
            form["url"] = clean_url

        if flair_id and flair_id.strip():
            form["flair_id"] = flair_id.strip()
        if flair_text and flair_text.strip():
            form["flair_text"] = flair_text.strip()

        payload = self._request("POST", "/api/submit", form_data=form)
        data = (payload.get("json") or {}).get("data") or {}
        post_id = str(data.get("id") or "").strip()
        fullname = str(data.get("name") or (f"t3_{post_id}" if post_id else "")).strip()
        post_url = str(data.get("url") or "").strip()
        permalink = post_url
        if post_id and not permalink:
            permalink = f"https://www.reddit.com/r/{target}/comments/{post_id}/"
        return SubmissionResult(
            post_id=post_id,
            fullname=fullname,
            url=post_url or permalink,
            permalink=permalink,
            subreddit=target,
            title=clean_title,
        )

    def post_comment(self, *, parent_fullname: str, text: str) -> str:
        """Post a follow-up comment (e.g., source links) on a submitted post."""
        body = text.strip()
        if not parent_fullname.strip():
            raise ValueError("parent_fullname (e.g. 't3_abc123') is required.")
        if not body:
            raise ValueError("Comment text cannot be empty.")
        payload = self._request(
            "POST",
            "/api/comment",
            form_data={
                "api_type": "json",
                "thing_id": parent_fullname.strip(),
                "text": body,
                "raw_json": "1",
            },
        )
        things = ((payload.get("json") or {}).get("data") or {}).get("things") or []
        if things and isinstance(things[0], dict):
            return str((things[0].get("data") or {}).get("name") or "")
        return ""
