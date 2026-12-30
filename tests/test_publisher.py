"""Offline unit tests for reddit_publisher.publisher."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from reddit_publisher.publisher import (
    CatalogError,
    load_catalog,
    mark_published,
    pick_next_unpublished,
)


def test_repo_catalog_is_valid() -> None:
    entries = load_catalog(Path(__file__).resolve().parent.parent / "posts" / "catalog.json")
    assert len(entries) >= 5
    for entry in entries:
        title, body, _ = entry.render()
        assert 10 <= len(title) <= 300
        assert len(body) >= 100


def test_duplicate_slug_rejected(tmp_path: Path) -> None:
    bad = tmp_path / "catalog.json"
    bad.write_text(
        json.dumps(
            {
                "posts": [
                    {"slug": "dup", "title": "A", "summary": "S"},
                    {"slug": "dup", "title": "B", "summary": "S"},
                ]
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(CatalogError, match="Duplicate"):
        load_catalog(bad)


def test_pick_next_and_mark_published(tmp_path: Path) -> None:
    cat = tmp_path / "catalog.json"
    cat.write_text(
        json.dumps(
            {
                "posts": [
                    {"slug": "first", "title": "First", "summary": "S1"},
                    {"slug": "second", "title": "Second", "summary": "S2"},
                ]
            }
        ),
        encoding="utf-8",
    )
    entries = load_catalog(cat)
    state = {"published": {}}
    assert pick_next_unpublished(entries, state).slug == "first"
    state = mark_published(
        state,
        slug="first",
        post_id="p1",
        permalink="https://www.reddit.com/r/u_LectureCreative6684/comments/p1/",
        subreddit="u_LectureCreative6684",
        title="First",
    )
    assert pick_next_unpublished(entries, state).slug == "second"
