# Generated site

Everything in this directory except this README is generated output.

```bash
make demo    # or: make run
```

- `index.html` — home page
- `channels/<id>.html` — channel pages
- `signals/<id>.html` — signal detail pages
- `briefs/` — daily / weekly briefs and their index
- `api.html` — REST / MCP documentation page
- `sources.html` — local-first source workbench (browser draft editor, no API calls)
- `sources.json` — source snapshot embedded into the workbench, also useful for backup/export
- `channels.html` — local-first channel rule studio (sample-signal rule test)
- `channels.json` — channel/source/signal snapshot for the studio
- `feed.xml` — RSS
- `assets/` — stylesheet plus the source-manager and channel-studio modules

`assets/source-manager.js` / `.css` and `assets/channel-studio.js` / `.css` are
copied from `app/frontend/` and are not generated content. Both workbenches store
edits in browser `localStorage`; export a seed file, then apply it with
`python -m app.cli sources apply <file>` or seed + `make channels`.

Generated files are git-ignored: the site is reproducible from the database and
`app/site.py`, and a demo snapshot should not be mistaken for published content.
Because `sources.html` / `channels.html` embed source, channel and sample-signal
snapshots, do not publish a site generated from a private profile without reviewing
those pages.
