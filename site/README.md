# Built workbench

`site/app/` is the built Discovery One workbench. It is generated output:

```bash
make web-app
```

The source lives in `web/` (React + Vite). The API server mounts this
directory at `/app/`, so the workbench and the write endpoints share one
origin (`http://localhost:8080/app/`).

Everything here except this README is git-ignored.
