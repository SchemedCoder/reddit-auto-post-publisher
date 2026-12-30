"""Reddit Markdown formatters for educational AI/ML project showcases."""

from __future__ import annotations

import re
from collections.abc import Sequence

from .client import MAX_SELF_TEXT_CHARS, MAX_TITLE_CHARS
from .github_source import RepoSummary

_HASHTAG_LINE_RE = re.compile(r"(?m)^\s*(?:#[A-Za-z0-9_]+\s*)+$")
_INLINE_HASHTAG_RE = re.compile(r"(?<![/\w])#([A-Za-z][A-Za-z0-9_]{1,40})\b")


def clamp_title(title: str, max_chars: int = MAX_TITLE_CHARS) -> str:
    clean = re.sub(r"\s+", " ", title).strip()
    if len(clean) <= max_chars:
        return clean
    return clean[: max_chars - 3].rstrip() + "..."


def strip_hashtags(text: str) -> str:
    """Remove LinkedIn-style hashtag lines/tags so posts stay native to Reddit."""
    without_lines = _HASHTAG_LINE_RE.sub("", text)
    # Preserve Markdown headings (# Heading) because they have a space after '#'.
    cleaned = _INLINE_HASHTAG_RE.sub(r"\1", without_lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def format_catalog_post(
    *,
    title: str,
    summary: str,
    what_i_learned: Sequence[str],
    repo_url: str | None = None,
    live_url: str | None = None,
    try_this: str | None = None,
    discussion_question: str | None = None,
    include_links: bool = True,
) -> tuple[str, str, str | None]:
    """Format a catalog entry into (reddit_title, markdown_body, first_comment_links)."""
    reddit_title = clamp_title(title)
    bullets = "\n".join(f"- {item.strip()}" for item in what_i_learned if item.strip())

    sections: list[str] = [summary.strip()]
    if bullets:
        sections.append(f"### What I learned building it\n\n{bullets}")
    if try_this and try_this.strip():
        sections.append(f"### If you're learning this right now\n\n{try_this.strip()}")

    links_lines: list[str] = []
    if repo_url and repo_url.strip():
        links_lines.append(f"- Source code (GitHub): {repo_url.strip()}")
    if live_url and live_url.strip():
        links_lines.append(f"- Live demo: {live_url.strip()}")

    first_comment: str | None = None
    if links_lines:
        links_block = "Links for anyone who wants to inspect or run it locally:\n\n" + "\n".join(
            links_lines
        )
        if include_links:
            sections.append(f"### Code & Resources\n\n{links_block}")
        else:
            first_comment = links_block

    question = (
        discussion_question.strip()
        if discussion_question and discussion_question.strip()
        else (
            "What part of this pipeline or concept tripped you up the most "
            "when you first built it?"
        )
    )
    sections.append(f"---\n\n**Question:** {question}")

    body = "\n\n".join(sections).strip()
    if len(body) > MAX_SELF_TEXT_CHARS:
        body = body[: MAX_SELF_TEXT_CHARS - 3].rstrip() + "..."
    return reddit_title, body, first_comment


def format_repo_showcase(
    repo: RepoSummary,
    *,
    include_links: bool = True,
) -> tuple[str, str, str | None]:
    """Turn a public GitHub RepoSummary into an educational Reddit showcase post."""
    title = f"Notes from building {repo.name}"
    if repo.description:
        short_desc = repo.description.split(".")[0].strip()
        if len(title) + len(short_desc) + 3 <= 120:
            title = f"{title}: {short_desc}"
    summary = (
        repo.description
        or f"I put together **{repo.name}** as a hands-on project to learn the real trade-offs "
        "beyond notebook tutorials."
    )
    learned = list(repo.highlights) or [
        "Moving from a quick prototype to reproducible scripts and tests.",
        "Handling real edge cases and failure modes instead of only happy-path inputs.",
    ]
    if repo.language:
        learned.insert(0, f"Primary stack: {repo.language}.")
    return format_catalog_post(
        title=title,
        summary=summary,
        what_i_learned=learned,
        repo_url=repo.html_url,
        include_links=include_links,
    )
