# DockIsland

Island (menu bar) and dock for Windows 11, built with Python + PySide6 (QML).
Personal project, GPL-3.0. Status: phase 1A (skeleton + fake backend).

## Run (Windows)
```
tools\setup_dev.cmd
tools\run.cmd --fake
```
`--fake` uses the fake backend (no taskbar changes). Phase 1A never touches the taskbar.

## Emergency
Run `tools\restore_taskbar.cmd`. See `docs/STATE.md` for status and known issues.
