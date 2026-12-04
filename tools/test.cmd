@echo off
setlocal
cd /d "%~dp0\.."
set QT_QPA_PLATFORM=offscreen
.venv\Scripts\python.exe -m pytest -q
endlocal
