@echo off
cd /d "%~dp0"
if not exist .venv (
  py -3.13 -m venv .venv
  .venv\Scripts\python.exe -m pip install -r pc_server\requirements.txt
)
start "" cmd /c "timeout /t 6 >nul & start http://localhost:5000/"
.venv\Scripts\python.exe pc_server\server.py
pause
