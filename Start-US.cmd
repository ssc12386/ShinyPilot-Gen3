@echo off
setlocal
cd /d "%~dp0"
if not exist "build\app\run.py" (
    echo Build the mGBA sources and run mgba\stage_app.py first. See README.md.
    pause
    exit /b 1
)
where py >nul 2>&1
if errorlevel 1 (
    python "build\app\run.py" us
) else (
    py -3 "build\app\run.py" us
)
if errorlevel 1 (
    echo Check Python 3, Tkinter and your local files. See README.md.
    pause
)
