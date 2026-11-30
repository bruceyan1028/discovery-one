# Changelog

All notable changes are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/), versioning follows SemVer.

## [0.1.0] - 2026-11-24

Initial pre-release skeleton.

### Added

- Offline demo mode: synthetic signals, three example channels, daily brief and static site.
- Portable SQLite / MySQL storage layer with a single schema file.
- SSRF-safe fetcher: scheme/port allow-list, public-IP validation, pinned connections,
  per-hop redirect validation, size/time/redirect caps.
- Collectors: RSS/Atom, public JSON lists, CSS-described HTML lists, sitemaps.
- URL/guid/title dedupe with unique keys and idempotent writes.
- Rule-based taxonomy: topics, entities, regions, evidence, relevance; optional OpenAI-compatible
  LLM enrichment that degrades gracefully.
- Channel engine: dedicated sources, OR-ed include rules, AND-ed conditions, exclusions, region
  gates, `requireInclude` gates, explainable `matchedVia`.
- Daily/weekly briefs (Markdown + HTML), static site, RSS feed.
- REST API with structured filters, stats and briefs; OpenAPI docs.
- Read-only MCP server (stdio + `POST /mcp`) with 10 tools.
- Source onboarding agent: robots.txt, probing, trial runs, license confirmation, disabled-by-default
  saves.
- robots.txt enforced for probing, saving and every collection run (no override).
- Example sources re-curated to 20 public feeds on 2026-11-25; all checked against robots.txt.
  DeepMind, Microsoft and NIST point at working official topic feeds.
- Configurable `SOURCES_FILE` / `CHANNELS_FILE` / `DATA_FILE` for private source profiles kept out of git.
- Optional Feishu card delivery (self-built app required).
- `doctor` self-check and `job_runs` records.
- Channel evaluation script with precision/recall/noise reporting.
- Jina Reader collector for JS/anti-bot list pages, with optional `JINA_API_KEY` (BYO key; anonymous is rate-limited).
- Direct HTML site parser for Zhipu research; Qwen uses its official blog RSS as an alternate URL.
- Official X API v2 and YouTube Data API v3 collectors (metadata, titles and links only; BYO credentials).
- Optional Playwright browser collector for JS list pages, with raw-HTML fallback and a request-level SSRF guard.
- Per-source RSS fetch limits (`config.max_bytes` / `config.timeout`) for large podcast feeds and slow hosts.
- Local-first source workbench at `sources.html`: browser-only draft editing, bulk enable/disable, import/export,
  original-website links (with `config.website` for podcast platform feeds), and dependency guidance
  (X / YouTube / Jina / Playwright) with key-free alternatives where available.
- Source seeding now honors `enabled: false` for newly inserted sources.
- `sources apply` with dry-run/prune/keep-enabled, OPML import, and source health reporting.
- Local-first Channel Studio at `channels.html`: channel/rule editing, sample-signal rule test, and seed export.
- Generic Webhook and SMTP email delivery alongside optional Feishu; `deliver` CLI and worker wiring.
- 113-source full example profile (`seeds/*.full.json`) with `make demo-full`.
- Bounded worker retries and a Docker demo smoke job in CI.
- 102 offline tests covering SSRF, robots, channels, pipeline, API, MCP, onboarding, site output, workbenches, delivery, Jina, platform APIs and browser rendering.
- Documentation: install, sources, channels, onboarding agent, Feishu, architecture, legal gate.

### Known limitations

- No schema migrations in 0.1.x.
- No remote admin UI; onboarding is CLI/API, plus a local-only browser draft workbench (`sources.html`).
- MCP remote/hosted provider is not implemented.
- Example source URLs must be reviewed per deployment.
- HTML onboarding cannot handle JS-rendered pages, logins, captchas or anti-bot pages.
