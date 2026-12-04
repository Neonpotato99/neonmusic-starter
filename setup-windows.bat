@echo off
cd /d "%~dp0"
py -3.12 -V >nul 2>nul
if errorlevel 1 (
    echo Install Python 3.12 from https://www.python.org/downloads/
    echo Enable the Python launcher when installing, then run this file again.
    pause
    exit /b 1
)
py -3.12 -m pip install --only-binary=:all: -r requirements.txt
if errorlevel 1 (
    echo Could not install dependencies. Check your Python version and architecture.
    pause
    exit /b 1
)
py -3.12 setup_once.py
pause

