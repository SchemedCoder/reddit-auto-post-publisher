"""Offline unit tests for reddit_publisher.drafter."""

from __future__ import annotations

import json

import pytest

from reddit_publisher.drafter import choose_next_pillar, generate_reddit_draft
from reddit_publisher.http import HttpResponse
from reddit_publisher.signals import PILLARS, MarketSignal


class StubTransport:
    def __init__(self, response: HttpResponse) -> None:
        self.response = response

    def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
        timeout: float = 30.0,
    ) -> HttpResponse:
        return self.response


def test_choose_next_pillar_rotates_and_wraps() -> None:
    assert choose_next_pillar(None) == PILLARS[0]
    assert choose_next_pillar(PILLARS[0]) == PILLARS[1]
    assert choose_next_pillar(PILLARS[-1]) == PILLARS[0]


def test_gemini_draft_filters_hallucinated_urls_and_hashtags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    valid_url = "https://arxiv.org/abs/2612.00001"
    signal = MarketSignal(
        pillar="llm-and-rag-from-scratch",
        source="arXiv",
        title="Grounded RAG Notes",
        url=valid_url,
        summary="Practical lessons on hybrid retrieval.",
    )
    llm_payload = {
        "title": "Hybrid BM25 + Vector RAG notes #AI",
        "body_markdown": "**TL;DR:** Hybrid search beats blind vector search.\n\n#LLM #RAG",
        "title_alternatives": ["Alt 1"],
        "suggested_flair": "Resource",
        "source_urls": [valid_url, "https://hallucinated.example/fake"],
    }
    tx = StubTransport(
        HttpResponse(
            status_code=200,
            headers={},
            body=json.dumps(
                {
                    "candidates": [
                        {"content": {"parts": [{"text": json.dumps(llm_payload)}]}}
                    ]
                }
            ).encode(),
        )
    )
    draft = generate_reddit_draft(
        profile_markdown="Peer engineer voice.",
        pillar="llm-and-rag-from-scratch",
        signals=[signal],
        provider="gemini",
        date_str="2026-12-29",
        transport=tx,
    )
    assert draft.provider.startswith("gemini:")
    assert draft.source_urls == [valid_url]
    assert "#AI" not in draft.title
    assert "#RAG" not in draft.body_markdown


def test_template_draft_works_without_keys() -> None:
    draft = generate_reddit_draft(
        profile_markdown="",
        pillar="ml-fundamentals",
        signals=[],
        provider="template",
        date_str="2026-12-29",
    )
    assert draft.provider == "template"
    assert "TL;DR" in draft.body_markdown
    assert draft.recommended_subreddits[0] == "u_LectureCreative6684"
