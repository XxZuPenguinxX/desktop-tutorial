@echo off
cd /d "%~dp0\.."
.venv\Scripts\python.exe tools\spike0.py %*
