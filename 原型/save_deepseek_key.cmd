@echo off
setlocal
cd /d "%~dp0"
".venv\Scripts\python.exe" -B -X utf8 ".\manage_api_key.py" store
echo.
pause
