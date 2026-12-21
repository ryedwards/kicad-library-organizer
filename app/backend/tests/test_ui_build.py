"""The built web UI (app/frontend/dist) is committed so KPL runs without Node.js.
This fails when UI sources changed without a rebuild: run `npm run build` in app/frontend and commit dist/."""
from kilo import cli, config


def test_committed_ui_build_matches_sources():
    assert (config.FRONTEND_DIST / "index.html").exists(), "app/frontend/dist is missing: run `npm run build` in app/frontend"
    assert cli.ui_build_current(), ("app/frontend/dist is older than the UI sources: "
                                    "run `npm run build` in app/frontend and commit dist/")
