"""The built web UI (app/frontend/dist) is committed so KPL runs without Node.js.
This fails when UI sources changed without a rebuild: run `npm run build` in app/frontend and commit dist/."""
from kilo import cli, config


def test_committed_ui_build_matches_sources():
    assert (config.FRONTEND_DIST / "index.html").exists(), "app/frontend/dist is missing: run `npm run build` in app/frontend"
    assert cli.ui_build_current(), ("app/frontend/dist is older than the UI sources: "
                                    "run `npm run build` in app/frontend and commit dist/")


def test_tray_and_shortcut_icons_exist():
    """The tray icon and shortcuts load app/*.ico by path; a missing file shows as an empty tray slot."""
    import re
    from kilo import config, tray
    src = open(tray.__file__, encoding="utf-8").read()
    names = set(re.findall(r'"app" / "([\w.-]+\.ico)"', src))
    assert names and all((config.REPO_ROOT / "app" / n).exists() for n in names), names
