<div align="center">

# Reddit Auto-Post Publisher (AI/ML Learners)

### Official Reddit OAuth 2.0 API &bull; arXiv / HN / RSS / GitHub Signals &bull; 3&times;/Week GitHub Actions

<p>
  <a href="https://github.com/SchemedCoder/reddit-auto-post-publisher/actions/workflows/ci.yml">
    <img src="https://github.com/SchemedCoder/reddit-auto-post-publisher/actions/workflows/ci.yml/badge.svg" alt="CI Status" />
  </a>
  <img src="https://img.shields.io/badge/Target-u%2FLectureCreative6684-FF4500?logo=reddit&logoColor=white" alt="Reddit u/LectureCreative6684" />
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Runtime_Deps-0_(stdlib_only)-2ea44f" alt="Zero Runtime Dependencies" />
  <img src="https://img.shields.io/badge/Schedule-Mon%2C_Wed_%26_Fri_7%3A30_PM_IST-6366F1?logo=githubactions&logoColor=white" alt="Mon, Wed & Fri 7:30 PM IST" />
  <img src="https://img.shields.io/badge/License-MIT-F59E0B" alt="MIT License" />
</p>

<p>
  <strong>Thrice-weekly Reddit content automation built on pure Python stdlib for <a href="https://www.reddit.com/user/LectureCreative6684/">u/LectureCreative6684</a>.</strong><br/>
  Sister repository to <a href="https://github.com/SchemedCoder/linkedin-auto-post-publisher">linkedin-auto-post-publisher</a> — redesigned for Reddit-native Markdown,<br/>
  AI/ML learners, zero hashtags, arXiv signal grounding, Gmail review, and official <code>oauth.reddit.com/api/submit</code> publishing.
</p>

</div>

---

> [!IMPORTANT]
> **Reddit Data API Policy Note (2025–2026 Responsible Builder Policy)**
> Reddit closed instant self-service Data API app creation and now requires **manual approval** for new OAuth applications under its Responsible Builder Policy (and unauthenticated `.json` scraping is blocked).
> This repo therefore supports **two clean paths out of the box**:
> 1. **Full Automated Publishing** — once you have approved OAuth credentials (`REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_REFRESH_TOKEN`), GitHub Actions posts directly via `POST https://oauth.reddit.com/api/submit`.
> 2. **Zero-Friction Review & Paste Fallback** — even while approval is pending, the thrice-weekly workflow collects AI/ML signals, drafts Reddit-native Markdown, commits it to `drafts/`, and emails you copy-ready Title + Body + Target Subreddit + Flair suggestions.
>
> **Safety Default:** Scheduled auto-posts *always* target your own profile (`u_LectureCreative6684`), never third-party subreddits, to avoid spam bans and respect each subreddit's self-promotion rules.

---

## Architecture

```mermaid
flowchart LR
    subgraph W1["1. Thrice-Weekly Draft & Review (Mon, Wed & Fri · 7:30 PM IST)"]
        direction LR
        CRON1["Cron Trigger<br/>(0 14 * * 1,3,5 UTC)"] --> SIG["AI/ML Signal Collector<br/>(signals.py)"]
        ARX["arXiv Atom API"] --> SIG
        HN["Hacker News API"] --> SIG
        RSS["HF / PyTorch / Simon / DuckDB"] --> SIG
        GH["GitHub Topic Search"] --> SIG
        PROF["profile/profile.md<br/>(Learner Voice & Projects)"] --> DRF["Grounded Markdown Drafter<br/>(drafter.py)"]
        SIG --> DRF
        DRF --> GIT["Commit Draft + History<br/>(drafts/*.md)"]
        DRF --> MAIL["Gmail SMTP Review<br/>(Title + Body + Subreddits)"]
    end

    MAIL -->|"Approve / cross-post"| W2

    subgraph W2["2. Official Reddit Publisher (Mon, Wed & Fri · 8:30 PM IST or Manual)"]
        direction LR
        SRC["posts/catalog.json<br/>or Custom Approved Copy"] --> CLI["reddit-publish CLI<br/>(cli.py)"]
        CLI --> AUTH["OAuth 2.0 Refresh Token<br/>(oauth.reddit.com)"]
        AUTH --> POST["POST /api/submit<br/>(sr=u_LectureCreative6684)"]
        POST --> CMT["Optional POST /api/comment<br/>(Links in First Comment)"]
        CMT --> STATE["Persist Post ID & Permalink<br/>(posts/state.json)"]
    end
```

---

## 5 Rotating Content Pillars (Built for AI/ML Learners)

Every scheduled draft rotates across five pillars defined in [`profile/profile.md`](profile/profile.md) and tracked in [`drafts/history.json`](drafts/history.json):

| Order | Pillar ID | What AI/ML Learners Get | Default Subreddit Suggestions |
| :---: | :--- | :--- | :--- |
| 1 | `ml-fundamentals` | Intuition-first guides (metrics, leakage, splits, baselines, regularization) | `u/LectureCreative6684`, `r/LearnMachineLearning`, `r/datascience` |
| 2 | `llm-and-rag-from-scratch` | Chunking, BM25 vs. vectors, embeddings, reranking, grounded RAG evals | `u/LectureCreative6684`, `r/LocalLLaMA`, `r/LLMDevs` |
| 3 | `agentic-ai-patterns` | Tool calling, structured outputs, traces, retries, guardrails | `u/LectureCreative6684`, `r/AI_Agents`, `r/LocalLLaMA` |
| 4 | `mlops-for-learners` | FastAPI, Docker, MLflow, DuckDB, CI/CD, leaving notebooks behind | `u/LectureCreative6684`, `r/MLOps`, `r/dataengineering` |
| 5 | `ai-ml-roadmap-and-projects` | Study roadmaps, paper-to-code ideas, honest portfolio lessons | `u/LectureCreative6684`, `r/LearnMachineLearning`, `r/MachineLearning` |

*(See [`profile/subreddits.json`](profile/subreddits.json) for self-promotion and flair guidelines.)*

### Reddit-Native Design vs. LinkedIn

- **Zero hashtags** — `strip_hashtags()` removes `#Tag` lines and inline `#hashtags` while preserving Markdown `# Headings`.
- **TL;DR + Intuition + Gotcha + Weekend Exercise + Question** — formatted cleanly for Reddit readers who bookmark high-signal posts.
- **Links-in-first-comment option** — `--links-in-comment` keeps the post body pure text and places GitHub/source links in a follow-up comment via `POST /api/comment`.
- **Anti-hallucination URL filter** — every cited URL is verified verbatim against collected signals.

---

## Project Structure

```text
reddit-auto-post-publisher/
├── .github/workflows/
│   ├── ci.yml                     # Ruff lint + offline pytest + catalog validation
│   ├── draft-reddit.yml           # Mon, Wed & Fri 7:30 PM IST draft + Gmail review
│   ├── publish-reddit.yml         # Official /api/submit publishing (profile default)
│   └── instant-reddit-post.yml    # On-demand draft & optional live post
├── profile/
│   ├── profile.md                 # AI/ML learner voice guide & portfolio context
│   └── subreddits.json            # Subreddit playbook & self-promo guidelines
├── drafts/
│   ├── history.json               # Pillar rotation state + deduplicated URLs
│   └── 2026-12-29-ml-fundamentals.md  # Seed ready-to-post draft
├── posts/
│   ├── catalog.json               # 6 educational "What I learned building X" AI/ML posts
│   └── state.json                 # Published post IDs & permalinks
├── src/reddit_publisher/
│   ├── cli.py                     # `reddit-publish` CLI entrypoint
│   ├── client.py                  # /api/v1/me, /api/submit, /api/comment, flairs, rate limits
│   ├── config.py                  # Env/.env loader & profile/subreddit normalizer
│   ├── drafter.py                 # Gemini / OpenAI / template Reddit Markdown drafter
│   ├── github_source.py           # Public GitHub repo summary extractor (private guard)
│   ├── http.py                    # Stdlib urllib transport abstraction (mockable)
│   ├── mailer.py                  # Stdlib Gmail SMTP review email + credential check-in
│   ├── oauth.py                   # OAuth 2.0 auth code, refresh token & callback server
│   ├── publisher.py               # Catalog queue loader & state persistence
│   ├── signals.py                 # arXiv, Hacker News, RSS/Atom & GitHub signal collector
│   └── templates.py               # Reddit Markdown formatter & hashtag sanitizer
├── tests/                         # Offline unit tests (zero network calls)
├── .env.example
└── pyproject.toml
```

---

## Quick Start

```bash
# 1. Install (zero third-party runtime dependencies)
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# 2. Configure local environment
cp .env.example .env

# 3. Validate the 6 queued AI/ML project showcase posts
reddit-publish validate-catalog

# 4. Preview a draft locally (no API keys required)
reddit-publish draft-post --llm-provider template --skip-signals --dry-run

# 5. Preview publishing the next catalog item to u/LectureCreative6684
reddit-publish publish-next --dry-run
```

---

## Reddit OAuth 2.0 Setup

1. Review Reddit's **Responsible Builder Policy** and register / obtain approval for an OAuth app at `https://www.reddit.com/prefs/apps` (or Reddit's Developer Platform).
   - Set redirect URI to `http://localhost:8765/callback`.
   - Copy your **Client ID** and **Client Secret**.
2. Add `REDDIT_CLIENT_ID` and `REDDIT_CLIENT_SECRET` to `.env`.
3. Run the local consent flow (requests `duration=permanent` for a long-lived refresh token):
   ```bash
   reddit-publish oauth-login
   ```
4. Save the printed `REDDIT_REFRESH_TOKEN` as a GitHub Actions secret and verify:
   ```bash
   reddit-publish whoami
   ```

> **Note:** On Reddit, posting to your own user profile `u/LectureCreative6684` submits to `sr=u_LectureCreative6684`. This repo handles `u/LectureCreative6684`, `https://www.reddit.com/u/LectureCreative6684/...`, `profile`, and `u_LectureCreative6684` automatically.

---

## GitHub Actions Secrets & Variables

Add these under **Settings → Secrets and variables → Actions**:

| Name | Type | Used By | Purpose |
| :--- | :--- | :--- | :--- |
| `REDDIT_CLIENT_ID` | Secret | Publish | Approved Reddit OAuth app client ID |
| `REDDIT_CLIENT_SECRET` | Secret | Publish | Approved Reddit OAuth app client secret |
| `REDDIT_REFRESH_TOKEN` | Secret | Publish | Long-lived refresh token (`duration=permanent`, preferred) |
| `REDDIT_ACCESS_TOKEN` | Secret | Publish | Optional short-lived bearer token (~1h) |
| `REDDIT_PASSWORD` | Secret | Publish | Optional legacy script-app fallback only |
| `GEMINI_API_KEY` | Secret | Draft | Preferred LLM backend (`gemini-2.5-flash` + `2.5-flash-lite` fallback) |
| `OPENAI_API_KEY` | Secret | Draft | Optional alternative LLM backend (any OpenAI-compatible URL) |
| `GMAIL_USER` | Secret | Draft | Gmail SMTP sender address |
| `GMAIL_APP_PASSWORD` | Secret | Draft | 16-char Google App Password |
| `DRAFT_RECIPIENT_EMAIL` | Secret / Var | Draft | Optional — defaults to `GMAIL_USER` |
| `REDDIT_USERNAME` | Variable | Both | Defaults to `LectureCreative6684` |
| `REDDIT_DEFAULT_SUBREDDIT` | Variable | Publish | Defaults to `u_LectureCreative6684` |
| `REDDIT_USER_AGENT` | Variable | Publish | Defaults to `python:reddit-auto-post-publisher:v0.1.0 (by /u/LectureCreative6684)` |
| `REDDIT_CREDENTIAL_VERIFIED_AT` | Variable | Draft | Optional `YYYY-MM-DD` — triggers 75-day check-in banner in review emails |

### Adjusting the Schedule

Both workflows default to **thrice a week (Mon, Wed & Fri)**:
- Draft & Email Review: `cron: "0 14 * * 1,3,5"` (7:30 PM IST)
- Catalog Publish (profile default): `cron: "0 15 * * 1,3,5"` (8:30 PM IST)

To change frequency, edit the `cron` expression (e.g., `"0 14 * * 2,5"` for twice a week or `"0 14 1,15 * *"` for fortnightly).

---

## CLI Reference

| Command | Purpose |
| :--- | :--- |
| `reddit-publish oauth-login` | Interactive localhost OAuth 2.0 flow (`duration=permanent`) |
| `reddit-publish auth-url` | Print OAuth 2.0 consent URL for headless setups |
| `reddit-publish exchange-code --code <code>` | Exchange auth code for access + refresh tokens |
| `reddit-publish whoami` | Verify credentials via `GET /api/v1/me` |
| `reddit-publish list-flairs --subreddit <sr>` | List selectable link flairs via `/r/<sr>/api/link_flair_v2` |
| `reddit-publish validate-catalog` | Validate all entries and lengths in `posts/catalog.json` |
| `reddit-publish publish-next [--dry-run]` | Submit next queued AI/ML showcase & update `posts/state.json` |
| `reddit-publish post-repo --repo <name> [--dry-run]` | Generate & submit a public GitHub repo showcase |
| `reddit-publish post-text --title ... --text ...` | Submit custom self-post or link post |
| `reddit-publish draft-post [--topic ...] [--send-email]` | Collect AI/ML signals, draft Reddit Markdown, optionally email |

---

## Development

```bash
ruff check src tests
pytest -v
reddit-publish validate-catalog --catalog posts/catalog.json
```

<div align="center">
  <sub>Built by <a href="https://github.com/SchemedCoder">Navin Tigga</a> &bull; <a href="https://www.reddit.com/user/LectureCreative6684/">u/LectureCreative6684</a> &bull; Pure Python stdlib &bull; MIT License</sub>
</div>
