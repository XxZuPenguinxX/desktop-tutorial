@echo off
rem DockIsland emergency restore (stop the app, undo the journal, restart Explorer). Independent of the app.
rem Usage:  restore_taskbar.cmd [autohide] [confirm]     (the logic lives in restore_taskbar.ps1)
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0restore_taskbar.ps1" %*
set "RC=%ERRORLEVEL%"
echo %* | find /i "confirm" >nul && pause
endlocal & exit /b %RC%
