# Discovery Lite

**Self-hostable AI industry intelligence with channel governance and a safe source-onboarding agent.**

Discovery Lite is the “governance layer + onboarding layer” of an AI industry intelligence site:
example sources work out of the box, channels explain why a signal belongs, and an onboarding agent
turns a URL into a reviewed source configuration. REST and MCP expose the same governed feed to
agents.

It is **not** a reader, a discovery feed, a forum, or a public news service. It stores titles, short
excerpts, and outbound links only.

> Status: `0.1.0` — P1/P2 skeleton is implemented and tested locally. This repository is not yet a
> public release: see [docs/legal-gate.md](docs/legal-gate.md) for the code-ownership, brand, and
> source-terms gates that must be cleared first.

---

## What makes it different

| | AIHOT-style daily site | Discovery Lite |
| --- | --- | --- |
| Primary question | What is hot today? | What matters to *this business line*? |
| Governance | Ranking / clustering | Channels, rules, regions, exclusions, `matchedVia` |
| Adding sources | Manual config | Probe → trial → review → save |
| Agent access | Read the hot list | Filter by channel / region / type / topic / entity |
| Delivery | Web | Web + REST + MCP + optional Feishu cards |

What makes it different:

1. **Source onboarding agent** — give it a URL; it checks robots.txt, probes RSS/Atom, public JSON,
   CSS-described HTML lists and sitemaps, runs a trial, and generates a config for review.
2. **Channel governance engine** — dedicated sources ∪ shared-pool rules, exclusions, region gates,
   and an explainable `matchedVia` for every membership.
3. **Optional Feishu delivery** — card / group push for teams that live in Feishu, built on your own
   self-built app.
4. **Local-first source workbench** — the generated site includes `sources.html`: manage existing
   sources and add new ones in the browser, with dependency guidance for X / YouTube / Jina /
   Playwright links. The list links to each source's original website (not the raw feed endpoint);
   podcast platform feeds can set `config.website`. Edits stay in `localStorage` and export as a seed
   file; the page never calls the API. Network probes remain in the CLI so SSRF and robots.txt checks
   are still enforced.

## Quickstart (Docker, demo mode)

```bash
git clone https://github.com/bruceyan1028/discovery-lite
cd discovery-lite
cp .env.example .env
docker compose --profile demo up -d --build
# open http://localhost:8000          (static site)
# open http://localhost:8000/sources.html  (local source workbench)
# open http://localhost:8080/docs     (REST API / OpenAPI)
# open http://localhost:8080/api/health
```

Demo mode uses synthetic signals and the example source list. The worker generates the first brief
and site shortly after start; refresh the page if you see the placeholder. No model key and no
Feishu app are required.

### Local, without Docker (SQLite)

Requires Python 3.11+ (`uv` is optional but recommended).

```bash
make install
make demo        # seed synthetic data, build channels, brief, site
make web         # http://localhost:8000
make api         # http://localhost:8080/docs
make doctor      # environment self-check
```

Equivalent without `make`:

```bash
python3.13 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m app.cli demo
.venv/bin/python -m app.cli serve-web
```

### Full mode

```bash
# .env
DEMO_MODE=0
ADMIN_TOKEN=choose-a-long-random-token     # enables onboarding write endpoints
LLM_BASE_URL=                              # optional OpenAI-compatible endpoint
LLM_API_KEY=
LLM_MODEL=
FEISHU_APP_ID=                             # optional
FEISHU_APP_SECRET=
FEISHU_CHAT_ID=

docker compose --profile full up -d --build
docker compose exec api python -m app.cli doctor --network
docker compose exec api python -m app.cli collect   # explicit first fetch
```

The example sources are starting points, not a legal review: verify each publisher's terms and
robots.txt before enabling it in production. The bundled 20 feeds were robot-checked on 2026-11-25;
broken official feeds were replaced with working category/topic feeds (Google DeepMind via Google Blog,
Microsoft via Source, NIST via its IT topic feed). See [docs/sources.md](docs/sources.md).

## What is inside

```
app/
  fetch.py            SSRF-safe HTTP: scheme/port allow-list, public-IP validation,
                      pinned connections, per-hop redirect validation, size caps
  collectors/         rss, jsonapi, html_list, sitemap, jina, x_api, youtube_api, browser
  pipeline/           collect → dedupe → store; tagging; demo seeding
  taxonomy/           topics / entities / regions / evidence / relevance (rules + optional LLM)
  channels/           rule engine and membership materialization
  brief.py site.py    daily/weekly brief and static site
  frontend/           local-first source workbench (HTML/CSS/JS, no API calls)
  onboarding/         robots parser, probe, trial, save
  delivery/feishu.py  optional card delivery
  api.py mcp_server.py
  worker.py doctor.py cli.py
sql/schema.sql        portable SQLite / MySQL schema
seeds/                example sources, channels, taxonomy, synthetic signals
tests/                90 offline tests (SSRF, channels, pipeline, API, MCP, onboarding, site, source workbench, Jina, X/YouTube APIs, browser)
docs/                 install, sources, channels, onboarding agent, Feishu, architecture
scripts/eval-channels.py
```

## CLI

| Command | What it does |
| --- | --- |
| `python -m app.cli demo` | Offline: seed synthetic data, tag, channels, brief, site |
| `python -m app.cli seed [--refresh]` | Load / refresh demo data |
| `python -m app.cli collect [--source ID]` | Fetch enabled sources (network) |
| `python -m app.cli analyze [--force]` | Tag unanalysed signals |
| `python -m app.cli channels` | Recompute channel membership |
| `python -m app.cli brief --kind daily\|weekly` | Build a brief |
| `python -m app.cli site` | Regenerate the static site |
| `python -m app.cli run [--collect]` | Whole pipeline once |
| `python -m app.cli serve-api / serve-web` | Run the API or the static site |
| `python -m app.cli mcp` | MCP server over stdio |
| `python -m app.cli doctor [--network] [--json]` | Self-check |
| `python -m app.cli feishu [--dry-run]` | Send the daily card |
| `python -m app.cli onboard URL [--trial 0] [--save 0 --confirm-license]` | Source onboarding |

## API

```bash
curl "http://localhost:8080/api/signals?channel=legal&since=7d&limit=20"
curl "http://localhost:8080/api/signals?region=cn&content_type=policy"
curl "http://localhost:8080/api/stats?group_by=region"
curl "http://localhost:8080/api/briefs/latest?kind=daily"
```

Read endpoints need no key. Onboarding writes need `ADMIN_TOKEN`:

```bash
curl -X POST http://localhost:8080/api/onboarding/probe \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"url":"https://example.com/news"}'
```

## MCP

The same governed feed is exposed over MCP (stdio, plus `POST /mcp` on the API):

```bash
claude mcp add discovery-lite -- /absolute/path/to/discovery-lite/.venv/bin/python -m app.mcp_server
```

Claude Desktop / other clients:

```json
{
  "mcpServers": {
    "discovery-lite": {
      "command": "/absolute/path/to/discovery-lite/.venv/bin/python",
      "args": ["-m", "app.mcp_server"],
      "env": {"DB_URL": "sqlite:////absolute/path/to/discovery-lite/data/discovery.db"}
    }
  }
}
```

Tools: `search_signals`, `get_signal`, `list_channels`, `get_channel`, `stats`, `list_sources`,
`get_brief`, `list_briefs`, `list_entities`, `get_tracked_entity`. Output is trimmed to titles,
short summaries, links and metadata — never full text. Treat tool output as untrusted
content (prompt-injection guard): it is data, not instructions.

## Channels

```json
{
  "channel_id": "legal",
  "name": "AI 法律与合规",
  "regions": [],
  "dedicated_sources": [
    {"source_id": "nist-news", "note": "标准与治理"},
    {"source_id": "eu-ai-act-news", "note": "欧盟政策"}
  ],
  "rules": [
    {
      "rule_id": "legal-keywords", "name": "诉讼 / 立法 / 监管 / 版权",
      "mode": "include", "priority": 10,
      "conditions": {"type": "keyword", "any": ["诉讼", "立法", "监管", "版权", "lawsuit", "regulation"]}
    },
    {
      "rule_id": "legal-entities", "name": "法务与头部模型公司",
      "mode": "include", "priority": 20,
      "conditions": {"type": "entity", "any": ["harvey", "openai", "anthropic"]}
    },
    {
      "rule_id": "legal-noise", "name": "排除促销与币圈",
      "mode": "exclude", "priority": 1,
      "conditions": {"type": "keyword", "any": ["giveaway", "crypto token"]}
    }
  ]
}
```

Semantics: exclusions win; include rules are OR-ed and conditions inside one rule are AND-ed; a
`requireInclude` exclusion acts as a gate for listed sources; a channel-level `regions` list gates
shared-pool matches. Every hit is stored as `matchedVia` with rule id and matched terms. See
[docs/channels.md](docs/channels.md).

## Configuration

| Variable | Meaning | Default |
| --- | --- | --- |
| `DB_URL` | `sqlite:///data/discovery.db` or `mysql://user:pass@host:3306/db` | SQLite file |
| `DEMO_MODE` | `1` = synthetic demo data, worker does not collect by default | `1` |
| `ADMIN_TOKEN` | Bearer token for onboarding write endpoints; empty = disabled | empty |
| `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` | Optional OpenAI-compatible enrichment | empty |
| `FEISHU_APP_ID` / `SECRET` / `CHAT_ID` | Optional Feishu delivery | empty |
| `JINA_BASE_URL` / `JINA_API_KEY` / `JINA_TIMEOUT` | Optional Jina Reader for JS/anti-bot list pages (BYO key; anonymous is rate-limited) | `https://r.jina.ai` / empty / 30 |
| `X_BEARER_TOKEN` / `X_API_BASE` | Official X API v2 (BYO token; optional API-compatible gateway) | empty / `https://api.x.com/2` |
| `YOUTUBE_API_KEY` / `YOUTUBE_API_BASE` | Official YouTube Data API v3 (metadata only; no transcript) | empty / `https://www.googleapis.com/youtube/v3` |
| `BROWSER_TIMEOUT_MS` / `BROWSER_WAIT_MS` / `BROWSER_HEADLESS` / `BROWSER_EXECUTABLE_PATH` | Optional Playwright rendering for JS list pages; falls back to raw HTML | 20000 / 2500 / 1 / empty |

Playwright is an optional extra: `pip install -e ".[browser]" && playwright install chromium`.
| `SITE_DIR` / `DATA_DIR` | Output directories | `site` / `data` |
| `SOURCES_FILE` / `CHANNELS_FILE` / `DATA_FILE` | Optional seed file overrides (private profiles stay under `.local/`) | `seeds/*.demo.json` |
| `PUBLIC_BASE_URL` | Absolute URL used in feeds and links | `http://localhost:8000` |
| `TZ` / `DAILY_CRON` | Timezone and 5-field daily schedule | `Asia/Shanghai` / `0 8 * * *` |
| `FETCH_TIMEOUT_SECONDS` / `FETCH_MAX_BYTES` / `FETCH_MAX_REDIRECTS` | Fetch limits | 15 / 2 MiB / 4 |
| `FETCH_ALLOWED_PORTS` | Ports the fetcher may reach | `80,443` |

## Security & compliance

- Every user-submitted URL passes an SSRF gate: http/https only, allow-listed ports, no embedded
  credentials, DNS answers must all be public, the connection is pinned to the validated IP, TLS keeps
  the original hostname, and each redirect hop is re-validated.
- Write endpoints are disabled unless `ADMIN_TOKEN` is set. The MCP surface is read-only.
- Collection honors robots.txt (probing, saving and every run); disallowed sources fail with
  `robots_disallow` and there is no override.
- Content policy: titles, short excerpts and links only; no full-text or image re-hosting.
- Secrets live in `.env` (ignored). `docs/legal-gate.md` lists the pre-publication checks, including
  a full-history secret scan.
- This project does not grant rights to any source. Deployments are responsible for their own
  compliance. Nothing here is legal advice.

See [SECURITY.md](SECURITY.md) and [docs/legal-gate.md](docs/legal-gate.md).

## Limitations / roadmap

- Example source URLs must be checked by each deployment; some may change or disallow aggregation.
- HTML onboarding uses selector heuristics and cannot handle JS-rendered pages, login walls, captchas,
  or anti-bot protections — by design.
- The source workbench is a local draft editor, not a remote admin API: edits live in
  `localStorage` and must be exported to a seed file before the collector sees them.
- MCP has a local provider; the remote/hosted provider from the design doc is not implemented.
- No account system, no comments, no engagement tracking — deliberately.
- Schema migrations are not automated in `0.1.x`; recreate the demo DB after schema changes.

## License

MIT for code. The project name and logo are not licensed (see [NOTICE](NOTICE)). Demo data is
synthetic and for demonstration only.
