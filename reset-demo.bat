@echo off
cd /d "%~dp0backend"
call venv\Scripts\activate.bat
python seed.py --reset
pause
