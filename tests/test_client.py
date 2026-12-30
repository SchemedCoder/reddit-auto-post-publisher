"""Offline unit tests for reddit_publisher.client."""

from __future__ import annotations

import json
import urllib.parse

import pytest

from reddit_publisher.client import RedditApiError, RedditClient
from reddit_publisher.config import RedditConfig
from reddit_publisher.http import HttpResponse


class SequenceTransport:
    def __init__(self, responses: list[HttpResponse]) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, str, dict[str, str], bytes]] = []

    def request(
        self,
        method: str,
        url: str,
        headers: dict[str, str] | None = None,
        body: bytes | None = None,
        timeout: float = 30.0,
    ) -> HttpResponse:
        self.calls.append((method, url, dict(headers or {}), body or b""))
        return self.responses.pop(0)


def test_whoami_and_rate_limit_headers() -> None:
    tx = SequenceTransport(
        [
            HttpResponse(
                status_code=200,
                headers={
                    "X-Ratelimit-Used": "1",
                    "X-Ratelimit-Remaining": "99",
                    "X-Ratelimit-Reset": "45",
                },
                body=json.dumps(
                    {
                        "name": "LectureCreative6684",
                        "id": "t2_abc",
                        "link_karma": 12,
                        "comment_karma": 34,
                    }
                ).encode(),
            )
        ]
    )
    client = RedditClient(RedditConfig(access_token="tok"), transport=tx)
    user = client.whoami()
    assert user.username == "LectureCreative6684"
    assert user.comment_karma == 34
    assert client.last_rate_limit.remaining == 99.0


def test_submit_post_to_user_profile() -> None:
    tx = SequenceTransport(
        [
            HttpResponse(
                status_code=200,
                headers={},
                body=json.dumps(
                    {
                        "json": {
                            "errors": [],
                            "data": {
                                "id": "1abc23",
                                "name": "t3_1abc23",
                                "url": "https://www.reddit.com/r/u_LectureCreative6684/comments/1abc23/test/",
                            },
                        }
                    }
                ).encode(),
            )
        ]
    )
    client = RedditClient(RedditConfig(access_token="tok"), transport=tx)
    result = client.submit_post(
        subreddit="u/LectureCreative6684",
        title="Learning RAG from scratch",
        text="**TL;DR:** Chunking matters.",
    )
    assert result.post_id == "1abc23"
    assert result.subreddit == "u_LectureCreative6684"
    sent_form = urllib.parse.parse_qs(tx.calls[0][3].decode("utf-8"))
    assert sent_form["sr"] == ["u_LectureCreative6684"]
    assert sent_form["kind"] == ["self"]


def test_submit_post_surfaces_reddit_logical_errors_on_200() -> None:
    tx = SequenceTransport(
        [
            HttpResponse(
                status_code=200,
                headers={},
                body=json.dumps(
                    {
                        "json": {
                            "errors": [["RATELIMIT", "you are doing that too much", "ratelimit"]]
                        }
                    }
                ).encode(),
            )
        ]
    )
    client = RedditClient(RedditConfig(access_token="tok"), transport=tx)
    with pytest.raises(RedditApiError, match="RATELIMIT"):
        client.submit_post(subreddit="MLOps", title="Hello", text="World")


def test_request_refreshes_on_401() -> None:
    tx = SequenceTransport(
        [
            HttpResponse(status_code=401, headers={}, body=b"unauthorized"),
            HttpResponse(
                status_code=200,
                headers={},
                body=json.dumps({"access_token": "new_tok", "expires_in": 3600}).encode(),
            ),
            HttpResponse(
                status_code=200,
                headers={},
                body=json.dumps({"name": "LectureCreative6684", "id": "u1"}).encode(),
            ),
        ]
    )
    cfg = RedditConfig(
        access_token="stale_tok",
        refresh_token="ref_tok",
        client_id="cid",
        client_secret="sec",
    )
    user = RedditClient(cfg, transport=tx).whoami()
    assert user.username == "LectureCreative6684"
    assert tx.calls[2][2]["Authorization"] == "Bearer new_tok"
