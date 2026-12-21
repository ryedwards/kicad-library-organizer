#!/usr/bin/env sh
# KiLO, the Library Organizer for KiCad (macOS/Linux): runs in this terminal and opens in your browser.
# The first run installs uv (which brings its own Python) if it's missing.
cd "$(dirname "$0")/app/backend" || exit 1
if ! command -v uv >/dev/null 2>&1; then
  if [ -x "$HOME/.local/bin/uv" ]; then
    PATH="$HOME/.local/bin:$PATH"
  else
    echo "First run: installing uv (it sets up Python for KiLO)..."
    curl -LsSf https://astral.sh/uv/install.sh | sh || { echo "Couldn't install uv: see https://docs.astral.sh/uv/"; exit 1; }
    PATH="$HOME/.local/bin:$PATH"
  fi
fi
command -v git >/dev/null 2>&1 || echo "Note: git isn't installed. KiLO will start, but you'll need git to get the parts library."
exec uv run --quiet kilo serve "$@"
