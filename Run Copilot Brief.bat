@echo off
title M365 Copilot - Morning Brief
echo.
echo  Starting M365 Copilot Morning Brief...
echo  (This window will close automatically when done)
echo.

:: Find Python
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

:: Run the script from the same folder as this .bat file
%PYTHON% "%~dp0launch_copilot.py"
