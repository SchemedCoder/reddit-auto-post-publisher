"""Environment configuration and validation for Reddit publishing."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_REDDIT_USERNAME = "LectureCreative6684"
DEFAULT_REDIRECT_URI = "http://localhost:8765/callback"
DEFAULT_GITHUB_OWNER = "SchemedCoder"
DEFAULT_USER_AGENT_PREFIX = "python:reddit-auto-post-publisher:v0.1.0"

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{3,20}$")
_SUBREDDIT_RE = re.compile(r"^(?:u_[A-Za-z0-9_-]{3,20}|[A-Za-z0-9][A-Za-z0-9_]{1,20})$")


class ConfigError(ValueError):
    """Raised when configuration values are missing or invalid."""


def normalize_username(value: str | None) -> str:
    """Strip optional u/ or /u/ prefixes and validate a Reddit username."""
    raw = (value or "").strip()
    if raw.startswith("https://") or raw.startswith("http://"):
        match = re.search(r"/(?:u|user)/([A-Za-z0-9_-]{3,20})", raw)
        if not match:
            raise ConfigError(f"Could not extract Reddit username from URL '{raw}'.")
        raw = match.group(1)
    raw = re.sub(r"^/?(?:u|user)/", "", raw, flags=re.IGNORECASE).strip("/")
    if not _USERNAME_RE.match(raw):
        raise ConfigError(
            f"Invalid Reddit username '{value}'. Expected 3-20 chars [A-Za-z0-9_-]."
        )
    return raw


def normalize_subreddit(value: str | None, *, default_username: str | None = None) -> str:
    """Normalize subreddit or user-profile target ('u/foo' -> 'u_foo', 'r/MLOps' -> 'MLOps')."""
    raw = (value or "").strip()
    if not raw:
        if default_username:
            return f"u_{normalize_username(default_username)}"
        raise ConfigError("Subreddit target cannot be empty.")

    if raw.lower() in {"profile", "self", "me"}:
        if not default_username:
            raise ConfigError("REDDIT_USERNAME is required when target is 'profile'.")
        return f"u_{normalize_username(default_username)}"

    # Handle full profile or subreddit URLs
    if raw.startswith("https://") or raw.startswith("http://"):
        user_match = re.search(r"/(?:u|user)/([A-Za-z0-9_-]{3,20})", raw)
        if user_match:
            return f"u_{user_match.group(1)}"
        sr_match = re.search(r"/r/([A-Za-z0-9_]+)", raw)
        if sr_match:
            raw = sr_match.group(1)
        else:
            raise ConfigError(f"Could not extract subreddit or profile from URL '{raw}'.")

    # Handle u/name, /u/name, r/name, /r/name
    user_prefix = re.match(r"^/?(?:u|user)/([A-Za-z0-9_-]{3,20})/?$", raw, flags=re.IGNORECASE)
    if user_prefix:
        return f"u_{user_prefix.group(1)}"
    raw = re.sub(r"^/?r/", "", raw, flags=re.IGNORECASE).strip("/")

    if not _SUBREDDIT_RE.match(raw):
        raise ConfigError(
            f"Invalid Reddit target '{value}'. Expected a subreddit name (e.g. "
            "'LearnMachineLearning') or profile ('u_LectureCreative6684')."
        )
    return raw


def default_user_agent(username: str) -> str:
    return f"{DEFAULT_USER_AGENT_PREFIX} (by /u/{username})"


def load_dotenv(path: str | Path = ".env") -> dict[str, str]:
    """Load simple KEY=VALUE lines from a .env file without overriding existing env vars."""
    env_path = Path(path)
    loaded: dict[str, str] = {}
    if not env_path.is_file():
        return loaded

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value
            loaded[key] = value
    return loaded


@dataclass(frozen=True)
class RedditConfig:
    username: str = DEFAULT_REDDIT_USERNAME
    default_subreddit: str = f"u_{DEFAULT_REDDIT_USERNAME}"
    user_agent: str = ""
    client_id: str | None = None
    client_secret: str | None = None
    redirect_uri: str = DEFAULT_REDIRECT_URI
    access_token: str | None = None
    refresh_token: str | None = None
    password: str | None = None
    github_owner: str = DEFAULT_GITHUB_OWNER
    github_token: str | None = None

    def __post_init__(self) -> None:
        username = normalize_username(self.username)
        sr = normalize_subreddit(self.default_subreddit, default_username=username)
        ua = (self.user_agent or "").strip() or default_user_agent(username)
        object.__setattr__(self, "username", username)
        object.__setattr__(self, "default_subreddit", sr)
        object.__setattr__(self, "user_agent", ua)

    @classmethod
    def from_env(cls, dotenv_path: str | Path | None = ".env") -> RedditConfig:
        if dotenv_path is not None:
            load_dotenv(dotenv_path)

        def _opt(name: str) -> str | None:
            val = os.environ.get(name, "").strip()
            return val or None

        username = _opt("REDDIT_USERNAME") or DEFAULT_REDDIT_USERNAME
        return cls(
            username=username,
            default_subreddit=_opt("REDDIT_DEFAULT_SUBREDDIT") or f"u_{username}",
            user_agent=_opt("REDDIT_USER_AGENT") or "",
            client_id=_opt("REDDIT_CLIENT_ID"),
            client_secret=_opt("REDDIT_CLIENT_SECRET"),
            redirect_uri=_opt("REDDIT_REDIRECT_URI") or DEFAULT_REDIRECT_URI,
            access_token=_opt("REDDIT_ACCESS_TOKEN"),
            refresh_token=_opt("REDDIT_REFRESH_TOKEN"),
            password=_opt("REDDIT_PASSWORD"),
            github_owner=_opt("GITHUB_OWNER") or DEFAULT_GITHUB_OWNER,
            github_token=_opt("GITHUB_TOKEN"),
        )

    @property
    def can_refresh(self) -> bool:
        return bool(self.refresh_token and self.client_id)

    @property
    def can_password_grant(self) -> bool:
        return bool(self.client_id and self.client_secret and self.username and self.password)

    @property
    def profile_url(self) -> str:
        return f"https://www.reddit.com/user/{self.username}/"
