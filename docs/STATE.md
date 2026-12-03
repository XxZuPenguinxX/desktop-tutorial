# STATE (handoff between sessions)

## Done
- 1A: repo skeleton, pyproject (PySide6 >= 6.8), platform interface (`platform/base.py`),
  fake backend, read-only Windows backend (monitors, battery, fullscreen check), Bridge, QML
  (Theme tokens M3 Expressive, Island pill with clock + battery), headless tests, tools\*.cmd.
- Phase 1A never changes the taskbar, work area, or registry.

## How to run (Windows)
1. `git pull`, checkout `phase-1a`
2. `tools\setup_dev.cmd` (creates .venv, installs deps)
3. `tools\test.cmd` (expect: 5 passed)
4. `tools\run.cmd --fake` then `tools\run.cmd` (real Windows backend, still read-only)

## Next: 1B
Config (JSON diffs, atomic, hot reload), theme loader, logging polish, safe mode (Shift),
`--diagnose`, i18n, spike 0 (RAM/CPU/GPU measurement, decides PySide6 vs C# for heavy modules).

## Known issues / to verify on Windows
- Window is a plain frameless tool window, NOT an AppBar yet (2A/2B).
- Per-monitor DPI scale is hardcoded 1.0 in WindowsBackend (TODO 2A).
- Fullscreen detection is basic (may flag the desktop/shell window); refined in 2C.
- Transparent background on Windows (D3D11) unverified: if the pill has a black/white box, report it.
- `tools\restore_taskbar.cmd` untested on real Windows: test in the VM first.

## Backlog
(empty)
