#!/usr/bin/env sh
# Launch the KPL Library Manager (opens in your browser).
cd "$(dirname "$0")/app/backend" || exit 1
command -v uv >/dev/null 2>&1 || { echo "uv is not installed: https://docs.astral.sh/uv/"; exit 1; }
exec uv run --quiet kpl serve "$@"
