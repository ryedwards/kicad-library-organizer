@echo off
setlocal
rem ============================================================================
rem  KPL Library Manager: double-click to start.
rem
rem  The first run sets everything up by itself (about a minute): it installs uv,
rem  which brings its own Python, and the packages KPL needs. Nothing else to do.
rem  KPL then opens in its own window (and keeps a green K icon in the system
rem  tray), where a short checklist gets your parts library and connects KiCad.
rem
rem  Console mode instead (shows errors as they happen):  kpl.cmd --console
rem ============================================================================
title KPL Library Manager
cd /d "%~dp0app\backend"

rem --- uv: already on PATH, or where its installer puts it, or install it now
where uv >nul 2>nul && goto have_uv
if exist "%USERPROFILE%\.local\bin\uv.exe" goto add_uv_path
echo.
echo  First run: installing uv (it sets up Python for KPL)...
echo.
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex"
if exist "%USERPROFILE%\.local\bin\uv.exe" goto add_uv_path
echo.
echo  Couldn't install uv automatically. Install it with:  winget install astral-sh.uv
echo  then double-click kpl.cmd again.
pause
exit /b 1
:add_uv_path
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
:have_uv

rem --- git is needed for the parts library (clone, updates, sharing). KPL starts without it.
where git >nul 2>nul && goto have_git
echo  Note: Git isn't installed. KPL will start, but to get the parts library, install
echo  Git for Windows from https://git-scm.com/download/win  or run:  winget install Git.Git
echo.
:have_git

if not exist ".venv\Scripts\pythonw.exe" echo  Preparing KPL, first run only (about a minute)...
uv sync --quiet
if errorlevel 1 goto sync_failed

if /i "%~1"=="--console" goto console
start "" ".venv\Scripts\pythonw.exe" -m kpl tray %*
exit /b 0

:console
rem pass the rest of the options on, e.g. kpl.cmd --console --port 9000
shift
set "ARGS="
:collect
if "%~1"=="" goto run_console
set "ARGS=%ARGS% %1"
shift
goto collect
:run_console
uv run --quiet kpl serve%ARGS%
exit /b

:sync_failed
echo.
echo  Setting up KPL's Python packages failed. The message above says why.
pause
exit /b 1
