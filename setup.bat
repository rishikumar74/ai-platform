@echo off
setlocal
title Nexus AI Platform - Setup
cd /d "%~dp0"

echo ============================================================
echo  Nexus - Unified AI Platform : one-time setup
echo ============================================================

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python was not found. Install Python 3.10 - 3.12 from https://www.python.org/downloads/
  echo         and tick "Add python.exe to PATH" during installation.
  pause & exit /b 1
)
where npm >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Node.js was not found. Install Node.js 18+ LTS from https://nodejs.org/
  pause & exit /b 1
)

echo.
echo [1/5] Creating Python virtual environment (backend\venv)...
cd backend
if not exist venv (
  python -m venv venv || (echo [ERROR] Could not create venv & pause & exit /b 1)
)
call venv\Scripts\activate.bat

echo.
echo [2/5] Installing backend packages (first time can take 5-10 minutes)...
python -m pip install --upgrade pip
pip install -r requirements.txt
if errorlevel 1 (
  echo [ERROR] pip install failed. See "Common errors" in README.md
  pause & exit /b 1
)

echo.
echo [3/5] Creating backend\.env ...
if not exist .env (
  copy .env.example .env >nul
  python -c "import secrets,re,io;p='.env';s=io.open(p,encoding='utf-8').read();s=s.replace('JWT_SECRET=change-me-to-a-long-random-string','JWT_SECRET='+secrets.token_hex(32));io.open(p,'w',encoding='utf-8').write(s)"
  echo       Created backend\.env  -  add your LLM_API_KEY there for full AI answers.
) else (
  echo       backend\.env already exists, keeping it.
)

echo.
echo [4/5] Creating database and demo data (downloads the embedding model on first run)...
python seed.py
call venv\Scripts\deactivate.bat
cd ..

echo.
echo [5/5] Installing frontend packages...
cd frontend
call npm install
if errorlevel 1 (
  echo [ERROR] npm install failed. See "Common errors" in README.md
  pause & exit /b 1
)
cd ..

echo.
echo ============================================================
echo  Setup complete!  Run start.bat to launch the application.
echo  Demo login: demo@example.com / demo123
echo ============================================================
pause
