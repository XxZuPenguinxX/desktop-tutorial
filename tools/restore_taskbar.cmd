@echo off
rem DockIsland emergency restore. Independent of the app: needs only Windows.
rem Usage:  restore_taskbar.cmd            -> stop DockIsland, undo journal entries, restart Explorer
rem         restore_taskbar.cmd autohide   -> also force taskbar auto-hide OFF
setlocal
echo [1/4] Stopping DockIsland processes...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'dockisland' -or $_.Name -like 'DockIsland*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

set "JOURNAL=%LOCALAPPDATA%\DockIsland\undo_journal.json"
if exist "%JOURNAL%" (
  echo [2/4] Undoing changes recorded in the journal...
  powershell -NoProfile -Command "$k='HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StuckRects3'; $j=Get-Content -Raw '%JOURNAL%' | ConvertFrom-Json; foreach($e in $j){ if($e.kind -eq 'taskbar_autohide'){ $v=(Get-ItemProperty $k).Settings; $v[8]=[byte]$e.data.original; Set-ItemProperty $k Settings $v; 'taskbar auto-hide restored to ' + $e.data.original } else { 'nothing to do for ' + $e.kind } }"
  del "%JOURNAL%" >nul 2>&1
) else (
  echo [2/4] No journal found, nothing to undo.
)

if /i "%1"=="autohide" (
  echo [3/4] Turning taskbar auto-hide off...
  powershell -NoProfile -Command "$k='HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StuckRects3'; $v=(Get-ItemProperty $k).Settings; if ($v[8] -eq 3) { $v[8]=2; Set-ItemProperty $k Settings $v; 'auto-hide turned off' } else { 'auto-hide was already off' }"
) else (
  echo [3/4] Skipping auto-hide change ^(pass "autohide" to turn it off^).
)

echo [4/4] Restarting Explorer...
taskkill /f /im explorer.exe >nul 2>&1
start "" explorer.exe
echo Done. If the taskbar is still wrong: Ctrl+Shift+Esc, File, Run new task, explorer.exe
endlocal
