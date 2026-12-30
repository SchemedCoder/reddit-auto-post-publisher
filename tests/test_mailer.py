"""Offline unit tests for reddit_publisher.mailer."""

from __future__ import annotations

from datetime import date

from reddit_publisher.drafter import GeneratedDraft
from reddit_publisher.mailer import build_credential_reminder, build_draft_email


def test_credential_reminder_threshold() -> None:
    assert build_credential_reminder("2026-12-01", today=date(2026, 12, 29)) is None
    msg = build_credential_reminder("2026-09-01", today=date(2026, 12, 29))
    assert msg is not None
    assert "reddit-publish whoami" in msg


def test_build_draft_email_contains_title_and_reddit_submit_link() -> None:
    draft = GeneratedDraft(
        date="2026-12-29",
        pillar="ml-fundamentals",
        title="Why accuracy lies on imbalanced data",
        body_markdown="**TL;DR:** Check PR-AUC.",
        title_alternatives=["Alt title"],
        recommended_subreddits=["u_LectureCreative6684", "LearnMachineLearning"],
        suggested_flair="Guide",
        source_urls=["https://arxiv.org/abs/2612.00001"],
        first_comment_links="Sources:\n- https://arxiv.org/abs/2612.00001",
        provider="template",
    )
    msg = build_draft_email(
        draft,
        sender="me@example.com",
        recipient="me@example.com",
        credential_verified_at="2026-09-01",
    )
    assert "Why accuracy lies on imbalanced data" in msg["Subject"]
    plain = msg.get_body(preferencelist=("plain",)).get_content()
    assert "u/LectureCreative6684" in plain
    assert "r/LearnMachineLearning" in plain
    assert "https://www.reddit.com/user/LectureCreative6684/submit" in plain
