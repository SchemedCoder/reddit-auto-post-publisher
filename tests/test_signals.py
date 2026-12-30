"""Offline unit tests for reddit_publisher.signals."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from reddit_publisher.signals import normalize_url, parse_feed_xml


def test_normalize_url_strips_utm_and_trailing_slash() -> None:
    url = "https://EXAMPLE.com/post/?utm_source=hn&id=42&ref=feed"
    assert normalize_url(url) == "https://example.com/post?id=42"


def test_parse_arxiv_atom_feed() -> None:
    recent = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    old = (datetime.now(UTC) - timedelta(days=45)).isoformat()
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title>Practical RAG Evaluation Methods</title>
        <id>http://arxiv.org/abs/2612.00001</id>
        <published>{recent}</published>
        <summary>A grounded study of retrieval recall and reranking.</summary>
        <link rel="alternate" type="text/html" href="https://arxiv.org/abs/2612.00001" />
      </entry>
      <entry>
        <title>Old Paper</title>
        <published>{old}</published>
        <summary>Should be filtered out.</summary>
        <link rel="alternate" href="https://arxiv.org/abs/2501.00001" />
      </entry>
    </feed>
    """.encode()
    cutoff = datetime.now(UTC) - timedelta(days=14)
    results = parse_feed_xml(
        xml,
        pillar="llm-and-rag-from-scratch",
        source_name="arXiv",
        cutoff=cutoff,
        keywords=("RAG", "reranking"),
    )
    assert len(results) == 1
    assert results[0].title == "Practical RAG Evaluation Methods"
    assert results[0].url == "https://arxiv.org/abs/2612.00001"
