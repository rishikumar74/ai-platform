@echo off
cd /d "%~dp0"
start "Nexus Backend" cmd /k start-backend.bat
timeout /t 6 /nobreak >nul
start "Nexus Frontend" cmd /k start-frontend.bat
timeout /t 5 /nobreak >nul
start http://localhost:5173
echo Backend and frontend are starting in two new windows.
echo Close those windows to stop the application.
