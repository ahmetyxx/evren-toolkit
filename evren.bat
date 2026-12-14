@echo off
setlocal
cd /d "%~dp0"
set PYTHONPATH=%~dp0
".venv\Scripts\python.exe" -m evren_toolkit.cli %*
