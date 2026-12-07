@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" launch.py --stop
) else (
    where py >nul 2>&1
    if errorlevel 1 (
        python launch.py --stop
    ) else (
        py -3 launch.py --stop
    )
)
set "stop_exit=%errorlevel%"
if not "%stop_exit%"=="0" (
    echo Could not confirm shutdown. Check the server window and the message above.
    if /i not "%~1"=="--no-pause" pause
)
exit /b %stop_exit%
