"""Public GitHub repository metadata and README extractor (refuses private repos)."""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass

from .http import HttpTransport, UrllibTransport


class GitHubSourceError(RuntimeError):
    """Raised when a GitHub repo cannot be read or is private."""


@dataclass(frozen=True)
class RepoSummary:
    owner: str
    name: str
    description: str
    html_url: str
    language: str | None
    topics: list[str]
    highlights: list[str]


def _extract_highlights(readme_text: str, *, limit: int = 5) -> list[str]:
    highlights: list[str] = []
    for raw_line in readme_text.splitlines():
        line = raw_line.strip()
        if not line.startswith(("- ", "* ")):
            continue
        cleaned = re.sub(r"^[-*]\s+", "", line)
        cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
        cleaned = cleaned.replace("`", "").replace("**", "").strip()
        if len(cleaned) < 20 or len(cleaned) > 180:
            continue
        if cleaned.lower().startswith(("http", "note:", "todo")):
            continue
        highlights.append(cleaned)
        if len(highlights) >= limit:
            break
    return highlights


def fetch_public_repo_summary(
    *,
    owner: str,
    repo: str,
    github_token: str | None = None,
    transport: HttpTransport | None = None,
) -> RepoSummary:
    """Fetch public repository metadata and README highlights without cloning."""
    tx = transport or UrllibTransport()
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "reddit-auto-post-publisher/0.1 (+https://github.com/SchemedCoder)",
    }
    if github_token:
        headers["Authorization"] = f"Bearer {github_token}"

    meta_url = f"https://api.github.com/repos/{owner}/{repo}"
    meta_resp = tx.request("GET", meta_url, headers=headers, timeout=20.0)
    if meta_resp.status_code != 200:
        raise GitHubSourceError(
            f"Could not fetch GitHub repo '{owner}/{repo}' (HTTP {meta_resp.status_code})."
        )
    meta = meta_resp.json()
    if meta.get("private"):
        raise GitHubSourceError(
            f"Refusing to publish private repository '{owner}/{repo}'. "
            "Only public repositories can be showcased."
        )

    highlights: list[str] = []
    readme_resp = tx.request("GET", f"{meta_url}/readme", headers=headers, timeout=20.0)
    if readme_resp.status_code == 200:
        payload = readme_resp.json()
        encoded = str(payload.get("content") or "")
        if encoded:
            try:
                readme_text = base64.b64decode(encoded).decode("utf-8", errors="replace")
                highlights = _extract_highlights(readme_text)
            except ValueError:
                highlights = []

    return RepoSummary(
        owner=owner,
        name=str(meta.get("name") or repo),
        description=str(meta.get("description") or "").strip(),
        html_url=str(meta.get("html_url") or f"https://github.com/{owner}/{repo}"),
        language=str(meta["language"]) if meta.get("language") else None,
        topics=[str(t) for t in (meta.get("topics") or [])][:6],
        highlights=highlights,
    )
