"""Offline unit tests for reddit_publisher.templates."""

from __future__ import annotations

from reddit_publisher.templates import clamp_title, format_catalog_post, strip_hashtags


def test_strip_hashtags_preserves_markdown_headings() -> None:
    raw = "### Intuition\n\nUse BM25 before complex #RAG pipelines.\n\n#AI #MachineLearning #MLOps"
    cleaned = strip_hashtags(raw)
    assert cleaned.startswith("### Intuition")
    assert "#MachineLearning" not in cleaned
    assert "#RAG" not in cleaned
    assert "RAG pipelines." in cleaned


def test_clamp_title_respects_limit() -> None:
    long_title = "A" * 350
    clamped = clamp_title(long_title)
    assert len(clamped) == 300
    assert clamped.endswith("...")


def test_format_catalog_post_links_in_comment() -> None:
    title, body, comment = format_catalog_post(
        title="Test Post",
        summary="Summary text",
        what_i_learned=["Lesson one"],
        repo_url="https://github.com/SchemedCoder/skillforge-ai",
        include_links=False,
    )
    assert title == "Test Post"
    assert "https://github.com/SchemedCoder/skillforge-ai" not in body
    assert comment is not None
    assert "https://github.com/SchemedCoder/skillforge-ai" in comment
