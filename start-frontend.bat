@echo off
title Nexus Frontend (React :5173)
cd /d "%~dp0frontend"
if not exist node_modules (
  echo node_modules not found. Run setup.bat first.
  pause & exit /b 1
)
echo Starting React dev server on http://localhost:5173
call npm run dev
pause
