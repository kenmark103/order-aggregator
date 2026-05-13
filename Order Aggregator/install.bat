@echo off
setlocal
title Order Aggregator Installer

echo.
echo Order Aggregator - Installer
echo ============================
echo.

set "PYTHON_EXE="

if exist ".python\tools\python.exe" (
    set "PYTHON_EXE=.python\tools\python.exe"
)

if "%PYTHON_EXE%"=="" (
    py -3.12 --version >nul 2>&1
    if not errorlevel 1 set "PYTHON_EXE=py -3.12"
)

if "%PYTHON_EXE%"=="" (
    echo Python 3.12 was not found. Downloading portable Python 3.12 into .python...
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup_python312.ps1" -ProjectRoot "%~dp0"
    if errorlevel 1 (
        echo [ERROR] Could not prepare Python 3.12.
        pause
        exit /b 1
    )
    set "PYTHON_EXE=.python\tools\python.exe"
)

echo Using:
%PYTHON_EXE% --version
if errorlevel 1 (
    echo [ERROR] Python 3.12 check failed.
    pause
    exit /b 1
)

echo.
echo [1/5] Creating virtual environment...
if exist "venv\" rmdir /s /q "venv"
%PYTHON_EXE% -m venv venv
if errorlevel 1 (
    echo [ERROR] Failed to create virtual environment.
    pause
    exit /b 1
)

echo.
echo [2/5] Installing dependencies...
call venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Dependency installation failed.
    pause
    exit /b 1
)

echo.
echo [3/5] Creating folders...
if not exist "credentials\" mkdir credentials
if not exist "data\" mkdir data
if not exist "data\temp\" mkdir data\temp

echo.
echo [4/5] Preparing .env...
if not exist ".env" (
    copy .env.example .env >nul
    echo Created .env from .env.example.
) else (
    echo .env already exists.
)

echo.
echo [5/5] Creating launcher...
(
echo @echo off
echo cd /d "%%~dp0"
echo call venv\Scripts\activate.bat
echo python run.py
echo pause
) > launch.bat

echo.
echo Done.
echo.
echo Next:
echo   1. Edit .env with GEMINI_API_KEY and SPREADSHEET_ID.
echo   2. Put Google OAuth credentials at credentials\credentials.json.
echo   3. Double-click launch.bat.
echo.
pause
