@echo off
cd /d "%~dp0"
python main.py
if errorlevel 1 (
    echo.
    echo [ERROR] Failed to start. Make sure Python 3.10+ is installed and added to PATH.
    pause
)
