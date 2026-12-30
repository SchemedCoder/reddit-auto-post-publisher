"""Offline unit tests for reddit_publisher.config."""

from __future__ import annotations

import pytest

from reddit_publisher.config import (
    ConfigError,
    RedditConfig,
    normalize_subreddit,
    normalize_username,
)


def test_normalize_username_variants() -> None:
    assert normalize_username("LectureCreative6684") == "LectureCreative6684"
    assert normalize_username("u/LectureCreative6684") == "LectureCreative6684"
    assert normalize_username("/u/LectureCreative6684/") == "LectureCreative6684"
    assert (
        normalize_username("https://www.reddit.com/u/LectureCreative6684/s/LCUWaKcSaQ")
        == "LectureCreative6684"
    )


def test_normalize_username_rejects_invalid() -> None:
    with pytest.raises(ConfigError):
        normalize_username("ab")
    with pytest.raises(ConfigError):
        normalize_username("bad name!")


def test_normalize_subreddit_variants() -> None:
    assert normalize_subreddit("u/LectureCreative6684") == "u_LectureCreative6684"
    assert normalize_subreddit("r/LearnMachineLearning") == "LearnMachineLearning"
    assert normalize_subreddit("/r/MLOps/") == "MLOps"
    assert (
        normalize_subreddit("https://www.reddit.com/u/LectureCreative6684/s/LCUWaKcSaQ")
        == "u_LectureCreative6684"
    )
    assert normalize_subreddit("profile", default_username="LectureCreative6684") == (
        "u_LectureCreative6684"
    )


def test_reddit_config_defaults_user_agent() -> None:
    cfg = RedditConfig(username="u/LectureCreative6684")
    assert cfg.username == "LectureCreative6684"
    assert cfg.default_subreddit == "u_LectureCreative6684"
    assert "u/LectureCreative6684" in cfg.user_agent
