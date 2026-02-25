@echo off
title M365 Copilot - Setup Scheduled Task
echo.
echo  This will register M365 Copilot Morning Brief
echo  to run automatically 10 minutes after you log in.
echo.

where python >nul 2>&1
if %errorlevel%==0 (
    set PYTHON=python
) else (
    where python3 >nul 2>&1
    if %errorlevel%==0 (
        set PYTHON=python3
    ) else (
        echo  ERROR: Python is not installed or not on PATH.
        echo  Please install Python from https://python.org
        pause
        exit /b 1
    )
)

%PYTHON% "%~dp0launch_copilot.py" --setup
echo.
pause
