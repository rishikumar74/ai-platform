@echo off
title Nexus Backend (FastAPI :8000)
cd /d "%~dp0backend"
if not exist venv (
  echo Virtual environment not found. Run setup.bat first.
  pause & exit /b 1
)
call venv\Scripts\activate.bat
echo Starting FastAPI on http://127.0.0.1:8000  (API docs: http://127.0.0.1:8000/docs)
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir app
pause
