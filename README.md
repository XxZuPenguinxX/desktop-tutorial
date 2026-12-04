# DockIsland

Island (menu-bar pill) and dock for Windows 11, built with Python + PySide6 (QML).
Personal project, GPL-3.0, Windows 11 only. Status: phase 2A done (see `docs/STATE.md`).

## Run (Windows)
```
tools\setup_dev.cmd
tools\test.cmd
tools\run.cmd --fake
tools\run.cmd
```
`--fake` uses a fake backend (no OS access). Without it the island uses the real Windows backend:
so far it only reads system state and styles its own window; it does not touch the taskbar or the registry yet.
Only one DockIsland runs per user; a second copy exits with code 3.

## Emergency
- `tools\restore_taskbar.cmd` stops DockIsland, undoes everything recorded in the undo journal and restarts Explorer
  (`autohide` also forces taskbar auto-hide off). `tools\make_kill_shortcut.cmd` puts a "DockIsland Kill" shortcut
  on the Desktop (it asks y/N first).
- `--safe` (or hold Shift while starting) runs with defaults and writes no settings.
- Tray menu / right-click on the island: report a bug (zip + template), restart, safe mode, quit.

See `docs/STATE.md` for the current status, rules and known issues.
