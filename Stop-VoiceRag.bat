@echo off
setlocal EnableExtensions EnableDelayedExpansion

if defined VOICERAG_DATA_DIR (
    set "DATA_DIR=%VOICERAG_DATA_DIR%"
) else (
    set "DATA_DIR=%LOCALAPPDATA%\VoiceRag"
)

set "PID_FILE=%DATA_DIR%\logs\pids.json"

if not exist "%PID_FILE%" (
    echo [VoiceRag] No active session found [%PID_FILE% does not exist].
    exit /b 0
)

echo [VoiceRag] Stopping processes listed in "%PID_FILE%"...
set "KILLED_ANY=0"

for /f "usebackq tokens=1,2 delims=:," %%A in ("%PID_FILE%") do (
    set "KEY_NAME=%%~A"
    set "KEY_NAME=!KEY_NAME: =!"
    set "KEY_NAME=!KEY_NAME:"=!"
    if not "!KEY_NAME!"=="" if not "!KEY_NAME:_pid=!"=="!KEY_NAME!" (
        set "RAW_PID=%%B"
        set "RAW_PID=!RAW_PID: =!"
        set "RAW_PID=!RAW_PID:"=!"
        if not "!RAW_PID!"=="" if not "!RAW_PID!"=="0" (
            taskkill /F /T /PID !RAW_PID! >nul 2>&1
            if !ERRORLEVEL! EQU 0 (
                echo   Stopped !KEY_NAME! [PID !RAW_PID!]
                set "KILLED_ANY=1"
            )
        )
    )
)

del /F /Q "%PID_FILE%" >nul 2>&1

if "%KILLED_ANY%"=="1" (
    echo [VoiceRag] All tracked VoiceRag processes have been terminated cleanly.
) else (
    echo [VoiceRag] No tracked processes were still running; cleaned up stale pids.json.
)

exit /b 0
