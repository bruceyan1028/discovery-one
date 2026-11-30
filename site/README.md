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
- `feed.xml` — RSS
- `assets/` — stylesheet plus the source-manager module

`assets/source-manager.js` / `.css` are copied from `app/frontend/` and are not
generated content. The workbench stores edits in browser `localStorage`; export a
seed file and run `python -m app.cli seed` to apply them.

Generated files are git-ignored: the site is reproducible from the database and
`app/site.py`, and a demo snapshot should not be mistaken for published content.
Because `sources.html` embeds the source snapshot, do not publish a site generated
from a private source profile without reviewing that page.
