@echo off
setlocal EnableExtensions

set "APP_DIR=%~dp0"
set "PY_EXE=%APP_DIR%runtime\python\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=%APP_DIR%.venv\Scripts\python.exe"

if not exist "%PY_EXE%" (
    echo [ERROR] Python runtime not found at "%APP_DIR%runtime\python\python.exe" or ".venv\Scripts\python.exe".
    pause
    exit /b 1
)

title VoiceRag Portable Server
"%PY_EXE%" "%APP_DIR%launcher.py" %*
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [VoiceRag] Launcher exited with error code %EXIT_CODE%.
    pause
)

exit /b %EXIT_CODE%
