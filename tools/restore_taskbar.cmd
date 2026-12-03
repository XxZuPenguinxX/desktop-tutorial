@echo off
rem DockIsland emergency restore. Independent of the app: needs only Windows.
rem Usage:  restore_taskbar.cmd            -> stop DockIsland, restart Explorer
rem         restore_taskbar.cmd autohide   -> also turn taskbar auto-hide OFF
setlocal
echo [1/3] Stopping DockIsland processes...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'dockisland' -or $_.Name -like 'DockIsland*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

if /i "%1"=="autohide" (
  echo [2/3] Turning taskbar auto-hide off...
  powershell -NoProfile -Command "$k='HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StuckRects3'; $v=(Get-ItemProperty $k).Settings; if ($v[8] -eq 3) { $v[8]=2; Set-ItemProperty $k Settings $v; 'auto-hide turned off' } else { 'auto-hide was already off' }"
) else (
  echo [2/3] Skipping auto-hide change ^(pass "autohide" to turn it off^).
)

echo [3/3] Restarting Explorer...
taskkill /f /im explorer.exe >nul 2>&1
start "" explorer.exe
echo Done. If the taskbar is still wrong: Ctrl+Shift+Esc, File, Run new task, explorer.exe
endlocal
