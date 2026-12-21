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

py -c "import tkinter" >nul 2>&1
if errorlevel 1 (
    echo Tkinter is missing. Reinstall Python and include Tcl/Tk and IDLE.
    pause
    exit /b 1
)

py -m hexed.desktop
if errorlevel 1 (
    echo.
    echo HEXED could not start. Check the message above, then try again.
    pause
)
