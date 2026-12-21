@echo off
cd /d "%~dp0"
where pythonw >nul 2>nul
if %errorlevel%==0 (
  start "" pythonw "%~dp0start_workbench.pyw"
  exit /b 0
)
where pyw >nul 2>nul
if %errorlevel%==0 (
  start "" pyw -3 "%~dp0start_workbench.pyw"
  exit /b 0
)
start "" python -X utf8 "%~dp0start_workbench.pyw"
