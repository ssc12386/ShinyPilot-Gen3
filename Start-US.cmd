@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 (
    python run.py us
) else (
    py -3 run.py us
)
if errorlevel 1 (
    echo Check Python 3, Tkinter and your local files. See README.md.
    pause
)
