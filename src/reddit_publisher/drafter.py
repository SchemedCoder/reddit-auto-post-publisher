"""LLM-backed Reddit Markdown draft generator with pillar rotation and grounding."""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .client import MAX_SELF_TEXT_CHARS
from .http import HttpTransport, UrllibTransport
from .signals import PILLAR_LABELS, PILLAR_SUBREDDITS, PILLARS, MarketSignal, normalize_url
from .templates import clamp_title, strip_hashtags

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


class DraftError(RuntimeError):
    """Raised when Reddit post drafting or history loading fails."""


@dataclass(frozen=True)
class DraftHistory:
    last_pillar: str | None
    used_urls: list[str]
    drafts: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "last_pillar": self.last_pillar,
            "used_urls": self.used_urls,
            "drafts": self.drafts,
        }


@dataclass(frozen=True)
class GeneratedDraft:
    date: str
    pillar: str
    title: str
    body_markdown: str
    title_alternatives: list[str]
    recommended_subreddits: list[str]
    suggested_flair: str
    source_urls: list[str]
    first_comment_links: str | None
    provider: str
    signals: list[MarketSignal] = field(default_factory=list)

    @property
    def char_count(self) -> int:
        return len(self.body_markdown)

    @property
    def next_pillar(self) -> str:
        return choose_next_pillar(self.pillar)

    def to_markdown(self) -> str:
        label = PILLAR_LABELS.get(self.pillar, self.pillar)
        next_label = PILLAR_LABELS.get(self.next_pillar, self.next_pillar)
        alt_titles_md = "\n".join(f"- {t}" for t in self.title_alternatives) or "- (none)"
        sources_md = "\n".join(f"- {u}" for u in self.source_urls) or "- (none)"
        subs_md = ", ".join(
            f"`u/{s[2:]}`" if s.startswith("u_") else f"`r/{s}`"
            for s in self.recommended_subreddits
        )
        comment_section = ""
        if self.first_comment_links:
            comment_section = (
                f"\n## Optional First Comment (Links)\n\n{self.first_comment_links}\n"
            )
        return (
            f"# Reddit Draft — {self.title}\n\n"
            f"- **Date:** {self.date}\n"
            f"- **Pillar:** {label} (`{self.pillar}`)\n"
            f"- **Recommended Targets:** {subs_md}\n"
            f"- **Suggested Flair:** {self.suggested_flair or 'Discussion / Resource'}\n"
            f"- **Provider:** `{self.provider}`\n"
            f"- **Title Length:** {len(self.title)} / 300\n"
            f"- **Body Length:** {self.char_count} / {MAX_SELF_TEXT_CHARS}\n"
            f"- **Next Scheduled Pillar:** {next_label}\n\n"
            f"## Title\n\n"
            f"{self.title}\n\n"
            f"## Ready-to-Post Markdown Body\n\n"
            f"{self.body_markdown}\n"
            f"{comment_section}\n"
            f"## Alternative Titles\n\n"
            f"{alt_titles_md}\n\n"
            f"## Grounded Sources\n\n"
            f"{sources_md}\n"
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date,
            "pillar": self.pillar,
            "pillar_label": PILLAR_LABELS.get(self.pillar, self.pillar),
            "title": self.title,
            "body_markdown": self.body_markdown,
            "title_length": len(self.title),
            "char_count": self.char_count,
            "title_alternatives": self.title_alternatives,
            "recommended_subreddits": self.recommended_subreddits,
            "suggested_flair": self.suggested_flair,
            "source_urls": self.source_urls,
            "first_comment_links": self.first_comment_links,
            "provider": self.provider,
            "next_pillar": self.next_pillar,
        }


def choose_next_pillar(last_pillar: str | None) -> str:
    if last_pillar in PILLARS:
        idx = (PILLARS.index(last_pillar) + 1) % len(PILLARS)
        return PILLARS[idx]
    return PILLARS[0]


def load_history(path: str | Path) -> DraftHistory:
    file_path = Path(path)
    if not file_path.is_file():
        return DraftHistory(last_pillar=None, used_urls=[], drafts=[])
    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise DraftError(f"Invalid JSON in draft history '{file_path}': {exc}") from exc
    if not isinstance(raw, dict):
        raise DraftError(f"Draft history '{file_path}' must be a JSON object.")
    last_pillar = raw.get("last_pillar")
    used_urls = raw.get("used_urls") or []
    drafts = raw.get("drafts") or []
    if not isinstance(used_urls, list) or not isinstance(drafts, list):
        raise DraftError(f"Draft history '{file_path}' has invalid list fields.")
    return DraftHistory(
        last_pillar=str(last_pillar) if isinstance(last_pillar, str) else None,
        used_urls=[str(u) for u in used_urls],
        drafts=[d for d in drafts if isinstance(d, dict)],
    )


def save_history(path: str | Path, history: DraftHistory) -> None:
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(json.dumps(history.to_dict(), indent=2) + "\n", encoding="utf-8")


def record_draft(
    history: DraftHistory,
    draft: GeneratedDraft,
    draft_file: str,
    *,
    max_used_urls: int = 200,
    max_entries: int = 100,
) -> DraftHistory:
    merged_urls = list(history.used_urls)
    seen = {normalize_url(u) for u in merged_urls}
    for url in draft.source_urls:
        norm = normalize_url(url)
        if norm and norm not in seen:
            merged_urls.append(url)
            seen.add(norm)
    merged_urls = merged_urls[-max_used_urls:]

    entries = list(history.drafts)
    entries.append(
        {
            "date": draft.date,
            "pillar": draft.pillar,
            "title": draft.title,
            "file": draft_file,
            "source_urls": draft.source_urls,
        }
    )
    entries = entries[-max_entries:]
    return DraftHistory(last_pillar=draft.pillar, used_urls=merged_urls, drafts=entries)


def build_draft_prompt(
    *,
    profile_markdown: str,
    pillar: str,
    signals: Sequence[MarketSignal],
    recent_titles: Sequence[str] = (),
    topic: str | None = None,
) -> str:
    label = PILLAR_LABELS.get(pillar, pillar)
    subs = ", ".join(PILLAR_SUBREDDITS.get(pillar, ("u_LectureCreative6684",)))
    cleaned_topic = (topic or "").strip()
    topic_block = (
        f"=== REQUESTED TOPIC / ANGLE (PRIORITIZE THIS) ===\n{cleaned_topic}\n\n"
        if cleaned_topic
        else ""
    )
    signal_lines = [
        (
            f"{idx}. [{sig.source}] {sig.title}\n"
            f"   URL: {sig.url}\n"
            f"   Date: {sig.published_at or 'recent'}\n"
            f"   Summary: {sig.summary}"
        )
        for idx, sig in enumerate(signals, start=1)
    ] or [
        "(No external signals retrieved — write an evergreen breakdown without fake stats.)"
    ]
    recent_block = "\n".join(f"- {t}" for t in recent_titles[-6:]) or "- (none yet)"
    return (
        "You are ghostwriting ONE helpful, Reddit-native post for people learning AI/ML.\n"
        f"Today's content pillar: {label} ({pillar}).\n"
        f"Candidate Reddit targets: {subs}\n\n"
        f"{topic_block}"
        "=== AUTHOR PROFILE & REDDIT VOICE GUIDE ===\n"
        f"{profile_markdown.strip()}\n\n"
        "=== RECENT POST TITLES (DO NOT REPEAT) ===\n"
        f"{recent_block}\n\n"
        "=== FRESH PUBLIC AI/ML SIGNALS ===\n"
        + "\n".join(signal_lines)
        + "\n\n"
        "=== STRICT OUTPUT RULES ===\n"
        "Return ONLY valid JSON (no markdown fences) with these exact keys:\n"
        "{\n"
        '  "title": "clear, non-clickbait Reddit post title (60-120 chars, max 280)",\n'
        '  "body_markdown": "educational Reddit Markdown post (1200-3200 chars)",\n'
        '  "title_alternatives": ["alt title 1", "alt title 2"],\n'
        '  "suggested_flair": "e.g. Discussion, Resource, Project, or Guide",\n'
        '  "source_urls": ["exact URLs copied verbatim from the signals above"]\n'
        "}\n"
        "Reddit style & grounding rules:\n"
        "- ZERO hashtags anywhere (no #AI, #MachineLearning, etc.).\n"
        "- Start with a short **TL;DR** or concrete problem statement — no corporate fluff.\n"
        "- Explain intuition clearly so beginners and intermediate learners actually bookmark it.\n"
        "- Include a 'Common mistake / gotcha' and a concrete 'Try this weekend' mini-exercise.\n"
        "- End with ONE genuine technical question inviting discussion.\n"
        "- Do NOT invent stats, benchmarks, quotes, or URLs. Only cite URLs from the list above.\n"
        "- Do NOT pitch, sell, or spam links; reference author projects only if truly useful.\n"
    )


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = _CODE_FENCE_RE.sub("", raw_text.strip()).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise DraftError("LLM response did not contain a JSON object.")
    try:
        parsed = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise DraftError(f"Failed to parse LLM JSON output: {exc}") from exc
    if not isinstance(parsed, dict):
        raise DraftError("LLM JSON output must be an object.")
    return parsed


def _build_first_comment_links(source_urls: Sequence[str]) -> str | None:
    if not source_urls:
        return None
    lines = ["Sources referenced in the post (kept in the comments for readability):", ""]
    lines.extend(f"- {url}" for url in source_urls)
    return "\n".join(lines)


def _filter_source_urls(raw_urls: Any, signals: Sequence[MarketSignal]) -> list[str]:
    allowed = {normalize_url(sig.url): sig.url for sig in signals}
    filtered: list[str] = []
    seen: set[str] = set()
    if isinstance(raw_urls, list):
        for candidate in raw_urls:
            if not isinstance(candidate, str):
                continue
            norm = normalize_url(candidate)
            if norm in allowed and norm not in seen:
                filtered.append(allowed[norm])
                seen.add(norm)
    if not filtered and signals:
        filtered = [sig.url for sig in signals[:2]]
    return filtered


def _finalize_draft(
    *,
    payload: dict[str, Any],
    pillar: str,
    date_str: str,
    provider: str,
    signals: Sequence[MarketSignal],
) -> GeneratedDraft:
    title = clamp_title(strip_hashtags(str(payload.get("title") or "").strip()))
    body_raw = str(payload.get("body_markdown") or payload.get("post_text") or "").strip()
    body = strip_hashtags(body_raw)
    if not title or not body:
        raise DraftError("LLM output must include non-empty 'title' and 'body_markdown'.")
    if len(body) > MAX_SELF_TEXT_CHARS:
        body = body[: MAX_SELF_TEXT_CHARS - 3].rstrip() + "..."

    alts_raw = payload.get("title_alternatives") or []
    alts = [
        clamp_title(strip_hashtags(str(a)))
        for a in alts_raw
        if isinstance(a, str) and a.strip()
    ][:3]
    source_urls = _filter_source_urls(payload.get("source_urls"), signals)
    suggested_flair = str(payload.get("suggested_flair") or "Discussion").strip() or "Discussion"

    return GeneratedDraft(
        date=date_str,
        pillar=pillar,
        title=title,
        body_markdown=body,
        title_alternatives=alts,
        recommended_subreddits=list(PILLAR_SUBREDDITS.get(pillar, ("u_LectureCreative6684",))),
        suggested_flair=suggested_flair,
        source_urls=source_urls,
        first_comment_links=_build_first_comment_links(source_urls),
        provider=provider,
        signals=list(signals),
    )


def _call_gemini(
    prompt: str,
    *,
    api_key: str,
    model: str = DEFAULT_GEMINI_MODEL,
    transport: HttpTransport | None = None,
) -> tuple[dict[str, Any], str]:
    tx = transport or UrllibTransport()
    candidates = [model]
    if model == DEFAULT_GEMINI_MODEL:
        candidates.append("gemini-2.5-flash-lite")

    last_error = ""
    for candidate in candidates:
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{candidate}:generateContent?key={api_key}"
        )
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.6,
                "responseMimeType": "application/json",
            },
        }
        body = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}

        for attempt in range(2):
            resp = tx.request("POST", url, headers=headers, body=body, timeout=60.0)
            if resp.status_code == 200:
                try:
                    data = resp.json()
                    text = data["candidates"][0]["content"]["parts"][0]["text"]
                    return _extract_json_object(str(text)), f"gemini:{candidate}"
                except (KeyError, IndexError, TypeError, ValueError) as exc:
                    raise DraftError(f"Unexpected Gemini response structure: {exc}") from exc
            last_error = f"HTTP {resp.status_code} ({candidate}): {resp.text[:240]}"
            if resp.status_code in {429, 503} and attempt == 0:
                time.sleep(1.5)
                continue
            break
    raise DraftError(f"Gemini drafting failed: {last_error}")


def _call_openai_compatible(
    prompt: str,
    *,
    api_key: str,
    model: str = DEFAULT_OPENAI_MODEL,
    base_url: str = DEFAULT_OPENAI_BASE_URL,
    transport: HttpTransport | None = None,
) -> tuple[dict[str, Any], str]:
    tx = transport or UrllibTransport()
    url = f"{base_url.rstrip('/')}/chat/completions"
    payload = {
        "model": model,
        "temperature": 0.6,
        "messages": [
            {
                "role": "system",
                "content": "Return ONLY valid JSON matching the requested schema.",
            },
            {"role": "user", "content": prompt},
        ],
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    resp = tx.request("POST", url, headers=headers, body=json.dumps(payload).encode("utf-8"))
    if resp.status_code != 200:
        raise DraftError(
            f"OpenAI-compatible drafting failed (HTTP {resp.status_code}): {resp.text[:240]}"
        )
    try:
        data = resp.json()
        text = data["choices"][0]["message"]["content"]
        return _extract_json_object(str(text)), f"openai:{model}"
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise DraftError(f"Unexpected OpenAI-compatible response structure: {exc}") from exc


def generate_template_draft(
    *,
    pillar: str,
    signals: Sequence[MarketSignal],
    date_str: str,
    topic: str | None = None,
) -> GeneratedDraft:
    """Zero-API-key fallback draft formatter grounded strictly in collected signals."""
    label = PILLAR_LABELS.get(pillar, pillar)
    heading_topic = (topic or "").strip() or label
    title = clamp_title(
        f"[{label}] Notes & resources worth reading if you're learning {heading_topic}"
    )

    if signals:
        bullets = "\n".join(
            f"- **{sig.title}** ({sig.source}): {sig.summary}" for sig in signals[:4]
        )
        source_urls = [sig.url for sig in signals[:4]]
        body = (
            f"**TL;DR:** A quick bi-weekly digest of recent **{label}** papers, posts, and repos "
            "worth studying if you're building practical AI/ML skills beyond toy notebooks.\n\n"
            f"### Worth reading this week\n\n{bullets}\n\n"
            "### Try this weekend\n\n"
            "Pick **one** item above, clone or read its core idea, and write a 10-line "
            "reproduction or benchmark comparing a naive baseline against the approach described. "
            "You'll retain far more than skimming ten threads.\n\n"
            "---\n\n"
            f"**Question:** Which **{label}** concept are you currently stuck on or trying to "
            "ship in a real project?"
        )
    else:
        source_urls = []
        body = (
            f"**TL;DR:** A practical **{label}** check-in for folks building AI/ML projects.\n\n"
            "### A simple rule that helped me learn faster\n\n"
            "- Build a tiny end-to-end baseline before adding complex frameworks.\n"
            "- Log inputs, failures, and evaluation scores early—don't rely on vibes.\n"
            "- Write down one thing that broke and how you fixed it.\n\n"
            "### Try this weekend\n\n"
            "Take one notebook you wrote recently and turn its core step into a single Python CLI "
            "with one unit test.\n\n"
            "---\n\n"
            f"**Question:** What's one **{label}** mistake you made early on that saved you hours "
            "once you spotted it?"
        )

    return GeneratedDraft(
        date=date_str,
        pillar=pillar,
        title=title,
        body_markdown=body,
        title_alternatives=[
            clamp_title(f"Bi-weekly {label} study notes for people learning AI/ML"),
            clamp_title(f"What caught my eye in {label} this week (and a weekend exercise)"),
        ],
        recommended_subreddits=list(PILLAR_SUBREDDITS.get(pillar, ("u_LectureCreative6684",))),
        suggested_flair="Resource",
        source_urls=source_urls,
        first_comment_links=_build_first_comment_links(source_urls),
        provider="template",
        signals=list(signals),
    )


def generate_reddit_draft(
    *,
    profile_markdown: str,
    pillar: str,
    signals: Sequence[MarketSignal],
    provider: str = "auto",
    recent_titles: Sequence[str] = (),
    topic: str | None = None,
    date_str: str | None = None,
    transport: HttpTransport | None = None,
) -> GeneratedDraft:
    """Generate a grounded Reddit Markdown draft using Gemini, OpenAI-compatible, or template."""
    today = date_str or datetime.now(UTC).date().isoformat()
    mode = provider.strip().lower()
    if mode not in {"auto", "gemini", "openai", "template"}:
        raise DraftError(f"Unsupported llm provider '{provider}'.")

    if mode == "template":
        return generate_template_draft(pillar=pillar, signals=signals, date_str=today, topic=topic)

    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    gemini_model = os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    openai_model = os.environ.get("OPENAI_MODEL", "").strip() or DEFAULT_OPENAI_MODEL
    openai_base = os.environ.get("OPENAI_BASE_URL", "").strip() or DEFAULT_OPENAI_BASE_URL

    prompt = build_draft_prompt(
        profile_markdown=profile_markdown,
        pillar=pillar,
        signals=signals,
        recent_titles=recent_titles,
        topic=topic,
    )

    if mode == "gemini":
        if not gemini_key:
            raise DraftError("GEMINI_API_KEY is required when --llm-provider gemini is selected.")
        payload, used_provider = _call_gemini(
            prompt, api_key=gemini_key, model=gemini_model, transport=transport
        )
        return _finalize_draft(
            payload=payload, pillar=pillar, date_str=today, provider=used_provider, signals=signals
        )

    if mode == "openai":
        if not openai_key:
            raise DraftError("OPENAI_API_KEY is required when --llm-provider openai is selected.")
        payload, used_provider = _call_openai_compatible(
            prompt,
            api_key=openai_key,
            model=openai_model,
            base_url=openai_base,
            transport=transport,
        )
        return _finalize_draft(
            payload=payload, pillar=pillar, date_str=today, provider=used_provider, signals=signals
        )

    # auto mode: prefer Gemini -> OpenAI -> template
    if gemini_key:
        payload, used_provider = _call_gemini(
            prompt, api_key=gemini_key, model=gemini_model, transport=transport
        )
        return _finalize_draft(
            payload=payload, pillar=pillar, date_str=today, provider=used_provider, signals=signals
        )
    if openai_key:
        payload, used_provider = _call_openai_compatible(
            prompt,
            api_key=openai_key,
            model=openai_model,
            base_url=openai_base,
            transport=transport,
        )
        return _finalize_draft(
            payload=payload, pillar=pillar, date_str=today, provider=used_provider, signals=signals
        )
    return generate_template_draft(pillar=pillar, signals=signals, date_str=today, topic=topic)
