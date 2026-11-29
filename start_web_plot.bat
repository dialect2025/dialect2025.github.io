@echo off
setlocal
cd /d "%~dp0"
python saqua_web.py --port 8765 --open
pause
