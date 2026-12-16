@echo off
cd /d "%~dp0"
if exist ".venv-cuda\Scripts\python.exe" (
    ".venv-cuda\Scripts\python.exe" -B launch.py
) else if exist ".venv-cdcp\Scripts\python.exe" (
    ".venv-cdcp\Scripts\python.exe" -B launch.py
) else (
    python -B launch.py
)
if errorlevel 1 pause
