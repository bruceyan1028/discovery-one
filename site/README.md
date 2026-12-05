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
- `assets/` — stylesheet plus the sidebar, source-manager and channel-studio modules

Every page renders the site's left rail (`app/site.py`, `sidebar()`): the menu with
its counts, Rolls (the channels), the lab queue (the two most recently updated
sources), and the call to action. `assets/sidebar.js` collapses it to an 88 px icon
rail (remembered in `localStorage`) and drives the tooltips; below 1180 px the rail
narrows, and at 900 px it becomes a drawer opened from the top bar. N toggles the
rail, S opens or closes the drawer, Esc closes it.

`assets/sidebar.js` / `.css`, `assets/source-manager.js` / `.css` and
`assets/channel-studio.js` / `.css` are copied from `app/frontend/` and are not
generated content. Both workbenches store edits in browser `localStorage`; export a
seed file, then apply it with `python -m app.cli sources apply <file>` or seed +
`make channels`.

Generated files are git-ignored: the site is reproducible from the database and
`app/site.py`, and a demo snapshot should not be mistaken for published content.
Because `sources.html` / `channels.html` embed source, channel and sample-signal
snapshots, do not publish a site generated from a private profile without reviewing
those pages.
