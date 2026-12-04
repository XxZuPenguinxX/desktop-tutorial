@echo off
rem Creates .venv and installs DockIsland in editable mode. Run from the repo root or tools\.
cd /d "%~dp0\.."
where py >nul 2>&1 && (py -3 -m venv .venv) || (python -m venv .venv)
if errorlevel 1 ( echo Could not create venv. Check Python install. & exit /b 1 )
call .venv\Scripts\python.exe -m pip install --upgrade pip
call .venv\Scripts\python.exe -m pip install -e ".[dev]"
echo Done. Run tools\run.cmd --fake
