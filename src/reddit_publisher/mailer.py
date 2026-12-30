"""Email draft review sender backed by Python's stdlib smtplib."""

from __future__ import annotations

import html
import os
import smtplib
import ssl
from dataclasses import dataclass
from datetime import UTC, date, datetime
from email.message import EmailMessage

from .client import MAX_SELF_TEXT_CHARS
from .drafter import GeneratedDraft
from .signals import PILLAR_LABELS

DEFAULT_SMTP_HOST = "smtp.gmail.com"
DEFAULT_SMTP_PORT = 465
CREDENTIAL_CHECK_DAYS = 90
CREDENTIAL_WARN_DAYS = 75


class MailerError(RuntimeError):
    """Raised when email configuration is incomplete or SMTP delivery fails."""


@dataclass(frozen=True)
class SmtpConfig:
    host: str = DEFAULT_SMTP_HOST
    port: int = DEFAULT_SMTP_PORT
    username: str = ""
    password: str = ""
    recipient: str = ""
    use_ssl: bool = True

    @classmethod
    def from_env(cls) -> SmtpConfig:
        username = (os.environ.get("SMTP_USER") or os.environ.get("GMAIL_USER") or "").strip()
        password = (
            os.environ.get("SMTP_PASSWORD") or os.environ.get("GMAIL_APP_PASSWORD") or ""
        ).strip()
        recipient = (os.environ.get("DRAFT_RECIPIENT_EMAIL") or username).strip()
        host = (os.environ.get("SMTP_HOST") or DEFAULT_SMTP_HOST).strip()
        port_raw = (os.environ.get("SMTP_PORT") or str(DEFAULT_SMTP_PORT)).strip()
        try:
            port = int(port_raw)
        except ValueError as exc:
            raise MailerError(f"SMTP_PORT must be an integer, got '{port_raw}'.") from exc
        return cls(
            host=host,
            port=port,
            username=username,
            password=password,
            recipient=recipient,
            use_ssl=port == 465,
        )

    def validate(self) -> None:
        missing = []
        if not self.username:
            missing.append("GMAIL_USER (or SMTP_USER)")
        if not self.password:
            missing.append("GMAIL_APP_PASSWORD (or SMTP_PASSWORD)")
        if not self.recipient:
            missing.append("DRAFT_RECIPIENT_EMAIL")
        if missing:
            raise MailerError(f"Missing email configuration: {', '.join(missing)}.")


def build_credential_reminder(
    verified_at: str | None,
    *,
    today: date | None = None,
) -> str | None:
    """Return a periodic OAuth credential health reminder when verified_at is >= 75 days ago."""
    raw = (verified_at or "").strip()
    if not raw:
        return None
    try:
        verified_date = date.fromisoformat(raw)
    except ValueError:
        return None
    current = today or datetime.now(UTC).date()
    age_days = (current - verified_date).days
    if age_days < CREDENTIAL_WARN_DAYS:
        return None
    return (
        f"Reddit OAuth check-in: credentials were last verified on {verified_date.isoformat()} "
        f"({age_days} days ago). Run `reddit-publish whoami` and confirm your app status under "
        "Reddit's Data API / Developer Platform policies."
    )


def _format_target(sr: str) -> str:
    return f"u/{sr[2:]}" if sr.startswith("u_") else f"r/{sr}"


def build_draft_email(
    draft: GeneratedDraft,
    *,
    sender: str,
    recipient: str,
    repo_url: str | None = None,
    credential_verified_at: str | None = None,
) -> EmailMessage:
    pillar_label = PILLAR_LABELS.get(draft.pillar, draft.pillar)
    next_label = PILLAR_LABELS.get(draft.next_pillar, draft.next_pillar)
    reminder = build_credential_reminder(credential_verified_at)
    targets = ", ".join(_format_target(sr) for sr in draft.recommended_subreddits)

    actions_url = (
        f"{repo_url.rstrip('/')}/actions/workflows/publish-reddit.yml"
        if repo_url
        else "https://github.com/SchemedCoder/reddit-auto-post-publisher/actions/workflows/publish-reddit.yml"
    )
    submit_url = "https://www.reddit.com/user/LectureCreative6684/submit"

    alt_titles_text = "\n".join(f"  - {t}" for t in draft.title_alternatives) or "  - (none)"
    sources_text = "\n".join(f"  - {u}" for u in draft.source_urls) or "  - (none)"
    reminder_text = f"\n\n⚠️ {reminder}\n" if reminder else ""
    comment_text = (
        f"\n\n--- OPTIONAL FIRST COMMENT (LINKS) ---\n{draft.first_comment_links}\n"
        if draft.first_comment_links
        else ""
    )

    plain = (
        f"Reddit Draft Ready for Review ({draft.date})\n"
        f"Pillar: {pillar_label} | Body: {draft.char_count}/{MAX_SELF_TEXT_CHARS} chars | "
        f"Next: {next_label}\n"
        f"Suggested Targets: {targets}\n"
        f"Suggested Flair: {draft.suggested_flair}\n"
        f"Generator: {draft.provider}"
        f"{reminder_text}\n\n"
        f"--- TITLE ({len(draft.title)}/300) ---\n\n"
        f"{draft.title}\n\n"
        f"--- READY-TO-POST MARKDOWN BODY ---\n\n"
        f"{draft.body_markdown}"
        f"{comment_text}\n\n"
        f"--- ALTERNATIVE TITLES ---\n{alt_titles_text}\n\n"
        f"--- GROUNDED SOURCES ---\n{sources_text}\n\n"
        f"--- HOW TO PUBLISH ---\n"
        f"Option A (API): Open {actions_url} -> mode: post-custom -> dry_run: false\n"
        f"Option B (Manual): Open {submit_url} and paste Title + Markdown Body.\n"
    )

    reminder_html = (
        f'<div style="background:#fff7ed;border:1px solid #fdba74;border-radius:8px;'
        f'padding:12px 14px;margin:16px 0;color:#9a3412;font-size:14px;">'
        f"<strong>Credential Check-In:</strong> {html.escape(reminder)}</div>"
        if reminder
        else ""
    )
    alt_html = "".join(
        f'<li style="margin-bottom:6px;">{html.escape(t)}</li>' for t in draft.title_alternatives
    )
    sources_html = "".join(
        f'<li style="margin-bottom:6px;"><a href="{html.escape(u)}" '
        f'style="color:#ff4500;">{html.escape(u)}</a></li>'
        for u in draft.source_urls
    )
    body_html = html.escape(draft.body_markdown).replace("\n", "<br>")
    comment_html = (
        '<h3 style="margin:18px 0 8px;font-size:15px;">Optional First Comment (Links)</h3>'
        '<div style="background:#f3f4f6;border:1px solid #e5e7eb;border-radius:8px;'
        f'padding:12px 14px;font-size:13px;">'
        f"{html.escape(draft.first_comment_links).replace(chr(10), '<br>')}</div>"
        if draft.first_comment_links
        else ""
    )

    html_body = (
        '<html><body style="font-family:-apple-system,Segoe UI,Roboto,Arial,sans-serif;'
        'color:#1f2937;max-width:700px;margin:0 auto;padding:20px;line-height:1.5;">'
        f'<h2 style="margin:0 0 6px;color:#ff4500;">Reddit Draft: {html.escape(draft.title)}</h2>'
        f'<p style="margin:0 0 16px;color:#6b7280;font-size:13px;">'
        f"<strong>Date:</strong> {html.escape(draft.date)} &bull; "
        f"<strong>Pillar:</strong> {html.escape(pillar_label)} &bull; "
        f"<strong>Targets:</strong> {html.escape(targets)} &bull; "
        f"<strong>Flair:</strong> {html.escape(draft.suggested_flair)} &bull; "
        f"<strong>Next:</strong> {html.escape(next_label)}</p>"
        f"{reminder_html}"
        '<div style="background:#fff;border:1px solid #d1d5db;border-radius:8px;'
        f'padding:12px 16px;margin-bottom:12px;font-size:15px;">'
        f"<strong>Title ({len(draft.title)}/300):</strong> {html.escape(draft.title)}</div>"
        '<div style="background:#f9fafb;border:1px solid #e5e7eb;border-radius:10px;'
        f'padding:18px 20px;font-size:14px;font-family:ui-monospace,SFMono-Regular,monospace;">'
        f"{body_html}</div>"
        f"{comment_html}"
        '<h3 style="margin:20px 0 8px;font-size:15px;">Alternative Titles</h3>'
        f'<ul style="margin:0 0 16px;padding-left:20px;font-size:14px;">{alt_html}</ul>'
        '<h3 style="margin:16px 0 8px;font-size:15px;">Grounded Sources</h3>'
        f'<ul style="margin:0 0 20px;padding-left:20px;font-size:14px;">{sources_html}</ul>'
        '<div style="border-top:1px solid #e5e7eb;padding-top:14px;font-size:13px;color:#4b5563;">'
        f'<strong>Publish via API:</strong> <a href="{html.escape(actions_url)}" '
        'style="color:#ff4500;">Open Publish Reddit Workflow</a> '
        '(choose <code>mode: post-custom</code>, set <code>dry_run: false</code>) &bull; '
        f'<strong>Or paste directly:</strong> <a href="{html.escape(submit_url)}" '
        'style="color:#ff4500;">Submit to u/LectureCreative6684</a>.</div>'
        "</body></html>"
    )

    msg = EmailMessage()
    msg["Subject"] = f"[Reddit Draft] {pillar_label} — {draft.title} ({draft.date})"
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content(plain)
    msg.add_alternative(html_body, subtype="html")
    return msg


def send_draft_email(
    draft: GeneratedDraft,
    config: SmtpConfig,
    *,
    repo_url: str | None = None,
    credential_verified_at: str | None = None,
) -> None:
    config.validate()
    msg = build_draft_email(
        draft,
        sender=config.username,
        recipient=config.recipient,
        repo_url=repo_url,
        credential_verified_at=credential_verified_at,
    )
    context = ssl.create_default_context()
    try:
        if config.use_ssl:
            with smtplib.SMTP_SSL(config.host, config.port, context=context, timeout=30) as smtp:
                smtp.login(config.username, config.password)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(config.host, config.port, timeout=30) as smtp:
                smtp.starttls(context=context)
                smtp.login(config.username, config.password)
                smtp.send_message(msg)
    except (OSError, smtplib.SMTPException) as exc:
        raise MailerError(f"Failed to send Reddit draft review email: {exc}") from exc
