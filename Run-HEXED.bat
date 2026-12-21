@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>&1
if errorlevel 1 (
    echo Python was not found. Install Python 3.10 or newer, then try again.
    echo Download: https://www.python.org/downloads/windows/
    pause
    exit /b 1
)

py -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 (
    echo HEXED needs Python 3.10 or newer. Install a newer version and try again.
    pause
    exit /b 1
)

py -m hexed.server
if errorlevel 1 (
    echo.
    echo HEXED could not start. If port 8765 is already in use, close the other app and retry.
    pause
)
