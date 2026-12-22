# Contributing to KiLO

Thanks for helping. Bug reports, fixes, docs and new supplier or KiCad support are all welcome.

## Before you start

- **Bugs and small fixes:** open a PR, or an issue first if you're not sure it's a bug.
- **Bigger changes** (new features, library format changes): open an issue to talk it through first, so
  your work doesn't go to waste.
- **Security problems:** don't open an issue. See [SECURITY.md](SECURITY.md).

## Making a change

1. Fork the repo and create a branch from `main`.
2. Set up and run KiLO from source: see [docs/development.md](docs/development.md).
   Test against a **copy** of a library (`KILO_LIBRARY=/path/to/copy`), never your real one.
3. Make the change, with a test when it changes behaviour (`app/backend/tests`).
4. If you touched the UI, run `npm run build` in `app/frontend` and commit `app/frontend/dist` too.
   People run KiLO without Node.js, so the built UI is in git and the tests check it's current.
5. Run the tests:
   ```sh
   cd app/backend && uv run pytest -q
   cd app/frontend && npm run build
   ```
6. Open a pull request and fill in the template.

## How PRs get merged

- `main` only changes through pull requests.
- The **App tests** check must pass. For a first-time contributor, the maintainer starts it.
- The code owner reviews and approves.
- Review conversations must be resolved.
- PRs are **squash-merged**, so the PR title becomes the commit message. Write it as a short, plain
  summary of the change ("Parts: filter by supplier").

## Ground rules

- **Library names end up in people's schematics.** Don't change the library format, part naming or
  `kpl.yaml` lightly. Never hard-code `KPL_`: use `config.LIB_NAME`, `config.ENV_VAR` and friends.
- **No secrets.** API keys live in the OS keychain, never in files, logs, the UI or test data.
- **No third-party data in the repo.** Supplier responses and EasyEDA/LCSC CAD data used by tests are
  fetched locally (`tests/fetch_fixtures.py`) and git-ignored.
- Keep it simple: one change per PR, and match the style of the code around it.

By contributing you agree your work is released under the [MIT License](LICENSE), and to follow the
[Code of Conduct](CODE_OF_CONDUCT.md).
