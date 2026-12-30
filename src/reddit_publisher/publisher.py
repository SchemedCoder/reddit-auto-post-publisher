"""Curated AI/ML project catalog queue and published-post state persistence."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .client import MAX_TITLE_CHARS
from .templates import format_catalog_post


class CatalogError(ValueError):
    """Raised when posts/catalog.json or posts/state.json is invalid."""


@dataclass(frozen=True)
class CatalogEntry:
    slug: str
    title: str
    summary: str
    what_i_learned: list[str]
    target_subreddit: str | None = None
    recommended_subreddits: list[str] | None = None
    repo: str | None = None
    repo_url: str | None = None
    live_url: str | None = None
    try_this: str | None = None
    discussion_question: str | None = None
    flair_text: str | None = None

    def render(self, *, include_links: bool = True) -> tuple[str, str, str | None]:
        return format_catalog_post(
            title=self.title,
            summary=self.summary,
            what_i_learned=self.what_i_learned,
            repo_url=self.repo_url,
            live_url=self.live_url,
            try_this=self.try_this,
            discussion_question=self.discussion_question,
            include_links=include_links,
        )


def load_catalog(path: str | Path = "posts/catalog.json") -> list[CatalogEntry]:
    file_path = Path(path)
    if not file_path.is_file():
        raise CatalogError(f"Catalog file not found: '{file_path}'.")
    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CatalogError(f"Invalid JSON in catalog '{file_path}': {exc}") from exc

    posts = raw.get("posts") if isinstance(raw, dict) else None
    if not isinstance(posts, list):
        raise CatalogError(f"Catalog '{file_path}' must contain a 'posts' list.")

    entries: list[CatalogEntry] = []
    seen_slugs: set[str] = set()
    for idx, item in enumerate(posts):
        if not isinstance(item, dict):
            raise CatalogError(f"Catalog entry #{idx + 1} must be an object.")
        slug = str(item.get("slug") or "").strip()
        title = str(item.get("title") or "").strip()
        summary = str(item.get("summary") or "").strip()
        learned = item.get("what_i_learned") or item.get("highlights") or []
        if not slug or not title or not summary:
            raise CatalogError(
                f"Catalog entry #{idx + 1} requires non-empty 'slug', 'title', and 'summary'."
            )
        if slug in seen_slugs:
            raise CatalogError(f"Duplicate catalog slug '{slug}'.")
        if len(title) > MAX_TITLE_CHARS:
            raise CatalogError(
                f"Catalog entry '{slug}' title exceeds {MAX_TITLE_CHARS} chars ({len(title)})."
            )
        if not isinstance(learned, list):
            raise CatalogError(f"Catalog entry '{slug}' field 'what_i_learned' must be a list.")
        seen_slugs.add(slug)

        rec = item.get("recommended_subreddits")
        entries.append(
            CatalogEntry(
                slug=slug,
                title=title,
                summary=summary,
                what_i_learned=[str(x) for x in learned],
                target_subreddit=str(item["target_subreddit"]).strip()
                if item.get("target_subreddit")
                else None,
                recommended_subreddits=[str(s) for s in rec] if isinstance(rec, list) else None,
                repo=str(item["repo"]).strip() if item.get("repo") else None,
                repo_url=str(item["repo_url"]).strip() if item.get("repo_url") else None,
                live_url=str(item["live_url"]).strip() if item.get("live_url") else None,
                try_this=str(item["try_this"]).strip() if item.get("try_this") else None,
                discussion_question=str(item["discussion_question"]).strip()
                if item.get("discussion_question")
                else None,
                flair_text=str(item["flair_text"]).strip() if item.get("flair_text") else None,
            )
        )
    return entries


def load_state(path: str | Path = "posts/state.json") -> dict[str, Any]:
    file_path = Path(path)
    if not file_path.is_file():
        return {"published": {}}
    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CatalogError(f"Invalid JSON in state '{file_path}': {exc}") from exc
    if not isinstance(raw, dict) or not isinstance(raw.get("published", {}), dict):
        raise CatalogError(f"State '{file_path}' must be an object with a 'published' map.")
    raw.setdefault("published", {})
    return raw


def save_state(path: str | Path, state: dict[str, Any]) -> None:
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def pick_next_unpublished(
    catalog: list[CatalogEntry],
    state: dict[str, Any],
) -> CatalogEntry | None:
    published = state.get("published") or {}
    for entry in catalog:
        if entry.slug not in published:
            return entry
    return None


def mark_published(
    state: dict[str, Any],
    *,
    slug: str,
    post_id: str,
    permalink: str,
    subreddit: str,
    title: str,
) -> dict[str, Any]:
    published = dict(state.get("published") or {})
    published[slug] = {
        "post_id": post_id,
        "permalink": permalink,
        "subreddit": subreddit,
        "title": title,
        "published_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    return {"published": published}
