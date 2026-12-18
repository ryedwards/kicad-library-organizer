@echo off
rem Double-click to start KPL. It runs in the system tray (green K icon) and opens your browser.
rem Right-click the tray icon to open it again or quit.  Console mode instead: kpl.cmd --console
cd /d "%~dp0app\backend"
where uv >nul 2>nul
if errorlevel 1 (
  echo uv is not installed. Install it with:  winget install astral-sh.uv
  echo then double-click kpl.cmd again.
  pause
  exit /b 1
)
uv sync --quiet
if errorlevel 1 ( pause & exit /b 1 )
if /i "%~1"=="--console" (
  title KPL Library Manager
  uv run --quiet kpl serve
  exit /b
)
start "" ".venv\Scripts\pythonw.exe" -m kpl tray %*
