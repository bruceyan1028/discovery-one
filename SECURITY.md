# Security Policy

## Supported versions

`0.1.x` is a pre-release skeleton. Security fixes are applied to the latest commit on the default
branch only.

## Reporting a vulnerability

Please **do not open a public issue** for security-sensitive reports. Report privately to the
maintainers through the hosting platform's private security advisory feature (or the contact listed
in the repository profile once published). Include:

- affected version / commit,
- a minimal reproduction,
- impact and any suggested fix.

We aim to acknowledge reports within 5 business days. This is a volunteer project with best-effort
response.

## Security model

Discovery Lite is a self-hosted, read-mostly service with no user accounts.

- **Untrusted input surface**: source URLs submitted to the onboarding agent. Every URL goes through
  `app/fetch.py`: http/https only, allow-listed ports, no embedded credentials, all DNS answers must
  be public, the connection is pinned to the validated IP, TLS keeps the original hostname, and each
  redirect hop is re-validated. Response size, time and redirect count are capped.
- **Write surface**: `/api/onboarding/*` is disabled unless `ADMIN_TOKEN` is set, and requires a
  constant-time bearer-token comparison. The MCP surface and all other API routes are read-only.
- **Fetched content** is treated as untrusted data: HTML is not executed, no JavaScript is run, no
  cookies are sent, and only titles, excerpts and links are stored.
- **Secrets** live in environment variables or `.env` (git-ignored). Nothing is stored in the
  database.
- **Content policy**: no full-text or image re-hosting; source links are preserved.
- **Database**: SQLite files and MySQL credentials are operator-managed; protect them with file
  permissions and network policy.

## Operator responsibilities

- Set a long random `ADMIN_TOKEN`, or leave it empty to keep onboarding disabled.
- Keep the API and onboarding endpoints behind TLS and, ideally, an IP allow-list or gateway auth.
- Restrict outbound network access to 80/443 and block private ranges at the network layer as well.
- Review every source's terms and robots.txt before enabling it.
- Back up the database; the generated `site/` directory is reproducible.
- Do not expose the MySQL port publicly.
- Run `doctor --network` after configuration changes.

## Out of scope

- Vulnerabilities in third-party services you configure (model endpoint, Feishu, MySQL).
- Misconfiguration that exposes `.env`, the database, or the admin token.
- Content disputes with publishers, copyright claims, or terms-of-service violations by a
  deployment. Those are the operator's responsibility.
- Denial of service through intentionally heavy sources; the fetcher caps size/time but does not
  rate-limit across sources.

## Hardening already in the code

- SSRF tests cover loopback, private ranges, cloud metadata addresses, redirect hops, DNS answers to
  private IPs, and response size.
- robots.txt is checked before probing, before saving, and before every collection run;
  a disallowed path fails closed and there is no override.
- Onboarding saves sources disabled by default; a trial must run before enabling.
- MCP tools are read-only and trim payloads.
- The static site contains no JavaScript, no external fonts, and no trackers.
