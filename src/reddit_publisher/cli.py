"""Command-line interface (`reddit-publish`) for Reddit Auto-Post Publisher."""

from __future__ import annotations

import argparse
import json
import os
import sys
import webbrowser
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from .client import RedditApiError, RedditClient
from .config import ConfigError, RedditConfig, normalize_subreddit
from .drafter import (
    DraftError,
    choose_next_pillar,
    generate_reddit_draft,
    load_history,
    record_draft,
    save_history,
)
from .github_source import GitHubSourceError, fetch_public_repo_summary
from .mailer import MailerError, SmtpConfig, send_draft_email
from .oauth import (
    DEFAULT_SCOPES,
    OAuthError,
    build_authorization_url,
    exchange_authorization_code,
    wait_for_oauth_callback,
)
from .publisher import (
    CatalogError,
    load_catalog,
    load_state,
    mark_published,
    pick_next_unpublished,
    save_state,
)
from .signals import PILLARS, collect_market_signals
from .templates import clamp_title, format_repo_showcase, strip_hashtags


def _write_step_summary(path: str | None, markdown: str) -> None:
    if not path:
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as fh:
        fh.write(markdown + "\n")


def _print_submission_preview(
    *,
    subreddit: str,
    title: str,
    body: str | None,
    url: str | None,
    kind: str,
    flair_text: str | None,
    first_comment: str | None,
) -> None:
    target = f"u/{subreddit[2:]}" if subreddit.startswith("u_") else f"r/{subreddit}"
    print(f"[DRY RUN] Target: {target} | Kind: {kind}")
    if flair_text:
        print(f"[DRY RUN] Flair: {flair_text}")
    print(f"[DRY RUN] Title ({len(title)}/300): {title}")
    if kind == "link":
        print(f"[DRY RUN] URL: {url}")
    else:
        print(f"\n--- Body ({len(body or '')}/40000 chars) ---\n{body}\n")
    if first_comment:
        print(f"--- First Comment ---\n{first_comment}\n")


def _cmd_auth_url(args: argparse.Namespace) -> int:
    cfg = RedditConfig.from_env()
    if not cfg.client_id:
        raise ConfigError("REDDIT_CLIENT_ID is required to generate an authorization URL.")
    scopes = tuple(args.scopes.split()) if args.scopes else DEFAULT_SCOPES
    url, state = build_authorization_url(
        client_id=cfg.client_id,
        redirect_uri=args.redirect_uri or cfg.redirect_uri,
        scopes=scopes,
        duration=args.duration,
    )
    print(f"State: {state}")
    print(f"Open this URL in your browser:\n{url}")
    return 0


def _cmd_exchange_code(args: argparse.Namespace) -> int:
    cfg = RedditConfig.from_env()
    if not cfg.client_id:
        raise ConfigError("REDDIT_CLIENT_ID is required.")
    tokens = exchange_authorization_code(
        code=args.code,
        client_id=cfg.client_id,
        client_secret=cfg.client_secret,
        redirect_uri=args.redirect_uri or cfg.redirect_uri,
        user_agent=cfg.user_agent,
    )
    print(f"Access token expires in: {tokens.expires_in}s")
    print(f"Granted scopes: {tokens.scope}")
    print(f"REDDIT_ACCESS_TOKEN={tokens.access_token}")
    if tokens.refresh_token:
        print(f"REDDIT_REFRESH_TOKEN={tokens.refresh_token}")
    else:
        print(
            "No refresh_token returned. Re-run auth-url with duration=permanent "
            "to receive a long-lived refresh token."
        )
    return 0


def _cmd_oauth_login(args: argparse.Namespace) -> int:
    cfg = RedditConfig.from_env()
    if not cfg.client_id:
        raise ConfigError("REDDIT_CLIENT_ID is required in .env or environment.")
    redirect = args.redirect_uri or cfg.redirect_uri
    url, state = build_authorization_url(
        client_id=cfg.client_id,
        redirect_uri=redirect,
        scopes=DEFAULT_SCOPES,
        duration="permanent",
    )
    print(f"Listening for OAuth callback on {redirect} ...")
    print(f"If the browser does not open automatically, visit:\n{url}\n")
    if not args.no_browser:
        webbrowser.open(url)
    code = wait_for_oauth_callback(
        redirect_uri=redirect,
        expected_state=state,
        timeout_seconds=args.timeout,
    )
    tokens = exchange_authorization_code(
        code=code,
        client_id=cfg.client_id,
        client_secret=cfg.client_secret,
        redirect_uri=redirect,
        user_agent=cfg.user_agent,
    )
    print("Authorization succeeded! Save these as GitHub Actions secrets:")
    if tokens.refresh_token:
        print(f"REDDIT_REFRESH_TOKEN={tokens.refresh_token}")
    print(f"REDDIT_ACCESS_TOKEN={tokens.access_token}")
    return 0


def _cmd_whoami(_args: argparse.Namespace) -> int:
    cfg = RedditConfig.from_env()
    user = RedditClient(cfg).whoami()
    print(
        json.dumps(
            {
                "username": user.username,
                "user_id": user.user_id,
                "link_karma": user.link_karma,
                "comment_karma": user.comment_karma,
                "profile_url": user.profile_url,
                "default_target_sr": f"u_{user.username}",
            },
            indent=2,
        )
    )
    return 0


def _cmd_list_flairs(args: argparse.Namespace) -> int:
    cfg = RedditConfig.from_env()
    flairs = RedditClient(cfg).list_link_flairs(args.subreddit)
    if not flairs:
        print("No selectable link flairs returned.")
        return 0
    for f in flairs:
        flag = " (mod only)" if f.mod_only else ""
        print(f"- {f.id}: {f.text}{flag}")
    return 0


def _cmd_validate_catalog(args: argparse.Namespace) -> int:
    entries = load_catalog(args.catalog)
    print(f"Catalog '{args.catalog}' is valid ({len(entries)} posts):")
    for idx, entry in enumerate(entries, start=1):
        title, body, _ = entry.render()
        print(
            f"  {idx}. [{entry.slug}] {len(title)}/300 title chars, "
            f"{len(body)} body chars — {title}"
        )
    return 0


def _resolve_flair_id(
    client: RedditClient | None,
    subreddit: str,
    flair_id: str | None,
    flair_text: str | None,
) -> str | None:
    if flair_id:
        return flair_id
    if not flair_text or client is None or subreddit.startswith("u_"):
        return None
    try:
        options = client.list_link_flairs(subreddit)
    except RedditApiError:
        return None
    target = flair_text.strip().lower()
    for opt in options:
        if not opt.mod_only and opt.text.strip().lower() == target:
            return opt.id
    return None


def _cmd_publish_next(args: argparse.Namespace) -> int:
    cfg = RedditConfig.from_env()
    catalog = load_catalog(args.catalog)
    state = load_state(args.state)
    entry = pick_next_unpublished(catalog, state)
    if entry is None:
        print("All catalog posts have already been published.")
        return 0

    target = normalize_subreddit(
        args.subreddit or entry.target_subreddit or cfg.default_subreddit,
        default_username=cfg.username,
    )
    include_links = not args.links_in_comment
    title, body, first_comment = entry.render(include_links=include_links)
    flair_text = args.flair_text or entry.flair_text

    if args.dry_run:
        _print_submission_preview(
            subreddit=target,
            title=title,
            body=body,
            url=None,
            kind="self",
            flair_text=flair_text,
            first_comment=first_comment,
        )
        return 0

    client = RedditClient(cfg)
    flair_id = _resolve_flair_id(client, target, args.flair_id, flair_text)
    result = client.submit_post(
        subreddit=target,
        title=title,
        text=body,
        kind="self",
        flair_id=flair_id,
        flair_text=flair_text,
    )
    if first_comment and result.fullname:
        client.post_comment(parent_fullname=result.fullname, text=first_comment)

    new_state = mark_published(
        state,
        slug=entry.slug,
        post_id=result.post_id,
        permalink=result.permalink,
        subreddit=result.subreddit,
        title=result.title,
    )
    save_state(args.state, new_state)
    print(f"Published '{entry.slug}' -> {result.permalink}")
    _write_step_summary(
        args.summary_file,
        f"### Published Reddit Catalog Post\n- **Slug:** `{entry.slug}`\n"
        f"- **Target:** `{result.subreddit}`\n- **Title:** {result.title}\n"
        f"- **Permalink:** {result.permalink}\n",
    )
    return 0


def _cmd_post_repo(args: argparse.Namespace) -> int:
    cfg = RedditConfig.from_env()
    owner = args.owner or cfg.github_owner
    summary = fetch_public_repo_summary(
        owner=owner,
        repo=args.repo,
        github_token=cfg.github_token,
    )
    target = normalize_subreddit(
        args.subreddit or cfg.default_subreddit,
        default_username=cfg.username,
    )
    title, body, first_comment = format_repo_showcase(
        summary, include_links=not args.links_in_comment
    )
    if args.dry_run:
        _print_submission_preview(
            subreddit=target,
            title=title,
            body=body,
            url=None,
            kind="self",
            flair_text=args.flair_text,
            first_comment=first_comment,
        )
        return 0

    client = RedditClient(cfg)
    flair_id = _resolve_flair_id(client, target, args.flair_id, args.flair_text)
    result = client.submit_post(
        subreddit=target,
        title=title,
        text=body,
        kind="self",
        flair_id=flair_id,
        flair_text=args.flair_text,
    )
    if first_comment and result.fullname:
        client.post_comment(parent_fullname=result.fullname, text=first_comment)
    print(f"Published repo showcase '{owner}/{args.repo}' -> {result.permalink}")
    _write_step_summary(
        args.summary_file,
        f"### Published Repo Showcase\n- **Repo:** `{owner}/{args.repo}`\n"
        f"- **Target:** `{result.subreddit}`\n- **Permalink:** {result.permalink}\n",
    )
    return 0


def _cmd_post_text(args: argparse.Namespace) -> int:
    cfg = RedditConfig.from_env()
    target = normalize_subreddit(
        args.subreddit or cfg.default_subreddit,
        default_username=cfg.username,
    )
    title = clamp_title(strip_hashtags(args.title))
    body = strip_hashtags(args.text) if args.text else None

    if args.kind == "self" and not body:
        raise ValueError("--text is required when --kind self.")
    if args.kind == "link" and not args.url:
        raise ValueError("--url is required when --kind link.")

    if args.dry_run:
        _print_submission_preview(
            subreddit=target,
            title=title,
            body=body,
            url=args.url,
            kind=args.kind,
            flair_text=args.flair_text,
            first_comment=args.first_comment,
        )
        return 0

    client = RedditClient(cfg)
    flair_id = _resolve_flair_id(client, target, args.flair_id, args.flair_text)
    result = client.submit_post(
        subreddit=target,
        title=title,
        text=body,
        url=args.url,
        kind=args.kind,
        flair_id=flair_id,
        flair_text=args.flair_text,
    )
    if args.first_comment and result.fullname:
        client.post_comment(parent_fullname=result.fullname, text=args.first_comment)
    print(f"Published post -> {result.permalink}")
    _write_step_summary(
        args.summary_file,
        f"### Published Custom Reddit Post\n- **Target:** `{result.subreddit}`\n"
        f"- **Title:** {result.title}\n- **Permalink:** {result.permalink}\n",
    )
    return 0


def _cmd_draft_post(args: argparse.Namespace) -> int:
    cfg = RedditConfig.from_env()
    history = load_history(args.history)
    pillar = args.pillar or choose_next_pillar(history.last_pillar)
    if pillar not in PILLARS:
        raise DraftError(f"Unknown pillar '{pillar}'. Choose from: {', '.join(PILLARS)}.")

    profile_path = Path(args.profile)
    profile_md = profile_path.read_text(encoding="utf-8") if profile_path.is_file() else ""

    signals = (
        []
        if args.skip_signals
        else collect_market_signals(
            pillar,
            days=args.days,
            max_signals=args.max_signals,
            exclude_urls=history.used_urls,
            github_token=cfg.github_token,
        )
    )
    recent_titles = [str(d.get("title") or "") for d in history.drafts if d.get("title")]
    date_str = args.date or datetime.now(UTC).date().isoformat()
    draft = generate_reddit_draft(
        profile_markdown=profile_md,
        pillar=pillar,
        signals=signals,
        provider=args.llm_provider,
        recent_titles=recent_titles,
        topic=args.topic,
        date_str=date_str,
    )

    draft_md = draft.to_markdown()
    out_path = Path(args.out_dir) / f"{draft.date}-{draft.pillar}.md"

    if args.out_json:
        json_path = Path(args.out_json)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps(draft.to_dict(), indent=2) + "\n", encoding="utf-8")

    if args.dry_run:
        print(draft_md)
        _write_step_summary(args.summary_file, draft_md)
        return 0

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(draft_md, encoding="utf-8")
    updated_history = record_draft(history, draft, out_path.as_posix())
    save_history(args.history, updated_history)
    print(f"Saved draft to {out_path} (provider={draft.provider}, signals={len(signals)})")
    _write_step_summary(args.summary_file, draft_md)

    if args.send_email:
        smtp_cfg = SmtpConfig.from_env()
        send_draft_email(
            draft,
            smtp_cfg,
            repo_url=args.repo_url,
            credential_verified_at=os.environ.get("REDDIT_CREDENTIAL_VERIFIED_AT"),
        )
        print(f"Sent review email to {smtp_cfg.recipient}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reddit-publish",
        description=(
            "Thrice-weekly Reddit Auto-Post Publisher for AI/ML learners (u/LectureCreative6684)."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_auth = sub.add_parser("auth-url", help="Print Reddit OAuth 2.0 consent URL.")
    p_auth.add_argument("--redirect-uri", default=None)
    p_auth.add_argument("--scopes", default=None, help="Space-separated scopes.")
    p_auth.add_argument("--duration", choices=["temporary", "permanent"], default="permanent")
    p_auth.set_defaults(func=_cmd_auth_url)

    p_ex = sub.add_parser("exchange-code", help="Exchange OAuth authorization code for tokens.")
    p_ex.add_argument("--code", required=True)
    p_ex.add_argument("--redirect-uri", default=None)
    p_ex.set_defaults(func=_cmd_exchange_code)

    p_login = sub.add_parser("oauth-login", help="Interactive local callback OAuth 2.0 login.")
    p_login.add_argument("--redirect-uri", default=None)
    p_login.add_argument("--timeout", type=float, default=180.0)
    p_login.add_argument("--no-browser", action="store_true")
    p_login.set_defaults(func=_cmd_oauth_login)

    p_me = sub.add_parser("whoami", help="Verify Reddit OAuth credentials via /api/v1/me.")
    p_me.set_defaults(func=_cmd_whoami)

    p_flairs = sub.add_parser("list-flairs", help="List available link flairs for a subreddit.")
    p_flairs.add_argument("--subreddit", required=True)
    p_flairs.set_defaults(func=_cmd_list_flairs)

    p_val = sub.add_parser("validate-catalog", help="Validate posts/catalog.json.")
    p_val.add_argument("--catalog", default="posts/catalog.json")
    p_val.set_defaults(func=_cmd_validate_catalog)

    p_next = sub.add_parser("publish-next", help="Publish next unpublished catalog entry.")
    p_next.add_argument("--catalog", default="posts/catalog.json")
    p_next.add_argument("--state", default="posts/state.json")
    p_next.add_argument("--subreddit", default=None)
    p_next.add_argument("--flair-id", default=None)
    p_next.add_argument("--flair-text", default=None)
    p_next.add_argument("--links-in-comment", action="store_true")
    p_next.add_argument("--dry-run", action="store_true")
    p_next.add_argument("--summary-file", default=None)
    p_next.set_defaults(func=_cmd_publish_next)

    p_repo = sub.add_parser("post-repo", help="Generate and post a public GitHub repo showcase.")
    p_repo.add_argument("--repo", required=True)
    p_repo.add_argument("--owner", default=None)
    p_repo.add_argument("--subreddit", default=None)
    p_repo.add_argument("--flair-id", default=None)
    p_repo.add_argument("--flair-text", default=None)
    p_repo.add_argument("--links-in-comment", action="store_true")
    p_repo.add_argument("--dry-run", action="store_true")
    p_repo.add_argument("--summary-file", default=None)
    p_repo.set_defaults(func=_cmd_post_repo)

    p_text = sub.add_parser("post-text", help="Publish custom Reddit self-post or link post.")
    p_text.add_argument("--title", required=True)
    p_text.add_argument("--text", default=None)
    p_text.add_argument("--url", default=None)
    p_text.add_argument("--kind", choices=["self", "link"], default="self")
    p_text.add_argument("--subreddit", default=None)
    p_text.add_argument("--flair-id", default=None)
    p_text.add_argument("--flair-text", default=None)
    p_text.add_argument("--first-comment", default=None)
    p_text.add_argument("--dry-run", action="store_true")
    p_text.add_argument("--summary-file", default=None)
    p_text.set_defaults(func=_cmd_post_text)

    p_draft = sub.add_parser("draft-post", help="Collect AI/ML signals and draft a Reddit post.")
    p_draft.add_argument("--profile", default="profile/profile.md")
    p_draft.add_argument("--history", default="drafts/history.json")
    p_draft.add_argument("--out-dir", default="drafts")
    p_draft.add_argument("--out-json", default=None)
    p_draft.add_argument("--pillar", default=None)
    p_draft.add_argument("--topic", default=None)
    p_draft.add_argument("--days", type=int, default=7)
    p_draft.add_argument("--max-signals", type=int, default=6)
    p_draft.add_argument(
        "--llm-provider",
        choices=["auto", "gemini", "openai", "template"],
        default="auto",
    )
    p_draft.add_argument("--date", default=None)
    p_draft.add_argument("--skip-signals", action="store_true")
    p_draft.add_argument("--send-email", action="store_true")
    p_draft.add_argument("--repo-url", default=None)
    p_draft.add_argument("--dry-run", action="store_true")
    p_draft.add_argument("--summary-file", default=None)
    p_draft.set_defaults(func=_cmd_draft_post)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (
        ConfigError,
        OAuthError,
        RedditApiError,
        CatalogError,
        DraftError,
        GitHubSourceError,
        MailerError,
        ValueError,
    ) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
