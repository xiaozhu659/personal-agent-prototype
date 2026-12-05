@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "PYTHON=.\原型\.venv\Scripts\python.exe"
set "PILOT=.\原型\run_real_profile_pilot.py"

if not exist "%PYTHON%" goto missing_python
if not exist "%PILOT%" goto missing_pilot

if "%~1"=="" (
    "%PYTHON%" -B -X utf8 "%PILOT%" --live
) else (
    "%PYTHON%" -B -X utf8 "%PILOT%" %*
)
set "EXIT_CODE=%ERRORLEVEL%"

echo.
pause
exit /b %EXIT_CODE%

:missing_python
echo Python environment not found:
echo %PYTHON%
goto failed

:missing_pilot
echo Pilot entry not found:
echo %PILOT%

:failed
set "EXIT_CODE=2"
pause
exit /b %EXIT_CODE%
