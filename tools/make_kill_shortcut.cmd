@echo off
rem Creates a "DockIsland Kill" shortcut on your Desktop (emergency stop + restore). It asks y/N first.
setlocal
set "TARGET=%~dp0restore_taskbar.cmd"
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\DockIsland Kill.lnk'); $s.TargetPath='%TARGET%'; $s.Arguments='confirm'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='shell32.dll,27'; $s.Save()"
echo Shortcut "DockIsland Kill" created on the Desktop.
endlocal
