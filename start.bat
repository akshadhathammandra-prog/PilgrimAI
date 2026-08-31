@echo off
title PilgrimAI - Local Offline Multi-Agent & RAG System
cd /d "%~dp0"

echo ======================================================================
echo           PilgrimAI - Local Multi-Agent & RAG System
echo ======================================================================
echo.

:: 1. Check Python Virtual Environment
if not exist ".venv\Scripts\python.exe" (
    echo [*] Virtual environment not found. Creating .venv...
    python -m venv .venv
    if errorlevel 1 (
        echo [!] Failed to create .venv. Please ensure Python 3.10+ is installed on PATH.
        pause
        exit /b 1
    )
    echo [*] Installing dependencies from requirements.txt...
    .venv\Scripts\pip.exe install -r requirements.txt
)

:: 2. Check local Ollama status
echo [*] Checking local Ollama status...
curl -s http://localhost:11434/api/tags >nul 2>&1
if %errorlevel% neq 0 (
    echo [!] Local Ollama is not running on port 11434.
    echo [*] Attempting to start Ollama in background...
    where ollama >nul 2>&1
    if %errorlevel% equ 0 (
        start /b ollama run qwen2.5:1.5b
        echo [*] Started Ollama with model qwen2.5:1.5b.
    ) else (
        echo [i] Ollama executable not found on PATH.
        echo [i] System will run with deterministic, 100%% grounded offline fallbacks.
    )
) else (
    echo [OK] Local Ollama service is active.
)

echo.
echo [*] Launching PilgrimAI Multi-Agent Server...
echo [*] Web UI will be available at: http://127.0.0.1:8000/
echo [*] Swagger API Docs at: http://127.0.0.1:8000/docs
echo.

:: Open default browser after a brief delay in the background
start "" cmd /c "timeout /t 3 /nobreak >nul & start http://127.0.0.1:8000/"

:: 3. Run FastAPI server
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

pause
