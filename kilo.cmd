@echo off
setlocal
rem ============================================================================
rem  KiLO, the Library Organizer for KiCad: double-click to start.
rem
rem  The first run sets everything up by itself (about a minute): it installs uv,
rem  which brings its own Python, and the packages KiLO needs. Nothing else to do.
rem  KiLO then opens in its own window (and keeps a green K icon in the system
rem  tray), where a short checklist gets your parts library and connects KiCad.
rem
rem  Console mode instead (shows errors as they happen):  kilo.cmd --console
rem ============================================================================
title KiLO
cd /d "%~dp0app\backend"

rem --- uv: already on PATH, or where its installer puts it, or install it now
where uv >nul 2>nul && goto have_uv
if exist "%USERPROFILE%\.local\bin\uv.exe" goto add_uv_path
echo.
echo  First run: installing uv (it sets up Python for KiLO)...
echo.
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if exist "%USERPROFILE%\.local\bin\uv.exe" goto add_uv_path
echo.
echo  Couldn't install uv automatically. Install it with:  winget install astral-sh.uv
echo  then double-click kilo.cmd again.
pause
exit /b 1
:add_uv_path
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
:have_uv

rem --- git is needed for the parts library (clone, updates, sharing). KiLO starts without it.
where git >nul 2>nul && goto have_git
echo  Note: Git isn't installed. KiLO will start, but to get the parts library, install
echo  Git for Windows from https://git-scm.com/download/win  or run:  winget install Git.Git
echo.
:have_git

if not exist ".venv\Scripts\pythonw.exe" echo  Preparing KiLO, first run only (about a minute)...
uv sync --quiet
if errorlevel 1 goto sync_failed

if /i "%~1"=="--console" goto console
start "" ".venv\Scripts\pythonw.exe" -m kilo tray %*
exit /b 0

:console
rem pass the rest of the options on, e.g. kilo.cmd --console --port 9000
shift
set "ARGS="
:collect
if "%~1"=="" goto run_console
set "ARGS=%ARGS% %1"
shift
goto collect
:run_console
uv run --quiet kilo serve%ARGS%
exit /b

:sync_failed
echo.
echo  Setting up KiLO's Python packages failed. The message above says why.
pause
exit /b 1
