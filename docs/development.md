# Developing KiLO

```
app/backend/    Python 3.12+, FastAPI: the `kilo` package (CLI, API, library engine)
  kilo/server.py       the HTTP API the UI talks to
  kilo/cli.py          the `kilo` commands
  kilo/library.py      reads and writes the library (symbols, footprints, models)
  kilo/kicad/          KiCad file formats (s-expressions, symbols, footprints, rendering)
  kilo/lcsc_cad/       LCSC/EasyEDA -> KiCad converter
  kilo/suppliers/      LCSC, DigiKey, Mouser
  kilo/health.py       health checks;  tests/  pytest
app/frontend/   React + Vite + Tailwind UI;  dist/ is the built UI, committed
kilo.cmd, kilo.sh      launchers
```

## Run it from source

```sh
cd app/backend
uv run kilo serve --reload          # API + built UI on :8765, restarts on Python changes
```

For UI work, also run the Vite dev server, which proxies `/api` to the backend:

```sh
cd app/frontend
npm install
npm run dev
```

Test against a copy of a library, not your real one: `KILO_LIBRARY=/path/to/copy uv run kilo serve --port 8799`.

## Tests

```sh
cd app/backend && uv run pytest -q
cd app/frontend && npm run build    # type-checks and builds the UI
```

The **App tests** GitHub check runs both on every push and pull request. It needs no library: KiLO falls back to its
`kpl.yaml` template.

## The built UI is committed

People run KiLO without Node.js, so `app/frontend/dist` is in git. **If you change the UI, run `npm run build` and commit
`dist/` with it.** `App tests` fails if `dist/` doesn't match the sources. (`kilo serve` rebuilds it for you when the sources
changed and Node.js is installed.)

## Pull requests

See [CONTRIBUTING.md](../CONTRIBUTING.md). In short:

- `main` only changes through squash-merged pull requests: the PR title becomes the commit message.
- `App tests` must pass, the owner approves (CODEOWNERS), and review conversations are resolved.
- One change per PR, with a test when it changes behaviour.
- Don't change the library format lightly: part and library names end up in users' schematics. A library's naming lives in its own `kpl.yaml`
  (`library.name`, `library.env_var`) and the code reads it from `config.LIB_NAME`, `config.ENV_VAR` and friends; never hard-code `KPL_`.
