@echo off
setlocal
title Nexus AI Platform - Update
cd /d "%~dp0"
echo ============================================================
echo  Nexus - applying update (your .env and data are kept)
echo ============================================================
if not exist backend\venv (
  echo No existing installation found. Run setup.bat instead.
  pause & exit /b 1
)
cd backend
call venv\Scripts\activate.bat
echo.
echo [1/3] Updating backend packages...
pip install -r requirements.txt
if errorlevel 1 ( echo [ERROR] pip install failed & pause & exit /b 1 )
if not exist .env (
  copy .env.example .env >nul
  echo       Created backend\.env from the example. Add your LLM_API_KEY.
)
echo.
echo [2/3] Upgrading the database (adds v3 tables and columns, keeps all data)...
python seed.py
call venv\Scripts\deactivate.bat
cd ..\frontend
echo.
echo [3/3] Updating frontend packages...
call npm install
cd ..
echo.
echo ============================================================
echo  Update complete. Run start.bat.
echo  Admin login: admin@example.com / admin123
echo ============================================================
pause
