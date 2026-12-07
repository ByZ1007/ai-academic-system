@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" launch.py
) else (
    where py >nul 2>&1
    if errorlevel 1 (
        python launch.py
    ) else (
        py -3 launch.py
    )
)
if errorlevel 1 (
    echo Startup failed. Check Python and run: python -m pip install -r requirements.txt
    pause
    exit /b 1
)
