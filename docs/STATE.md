# STATE (handoff between sessions)

## Done
- 1B: config (versioned JSON, diffs only, atomic + .bak, type validation, migrations, hot reload that
  ignores own writes), ThemeTokens (dark/light, accent, radius/motion scale, reduce_motion), safe mode
  (`--safe` or hold Shift), i18n vi/en, `--diagnose`, `tools\spike0.cmd`. 21 headless tests.
- 1A: repo skeleton, pyproject (PySide6 >= 6.8), platform interface (`platform/base.py`),
  fake backend, read-only Windows backend (monitors, battery, fullscreen check), Bridge, QML
  (Theme tokens M3 Expressive, Island pill with clock + battery), headless tests, tools\*.cmd.
- Phase 1A never changes the taskbar, work area, or registry.

## How to run (Windows)
1. `git pull`, checkout `phase-1a`
2. `tools\setup_dev.cmd` (creates .venv, installs deps)
3. `tools\test.cmd` (expect: 21 passed)
4. `tools\run.cmd --fake` then `tools\run.cmd` (real Windows backend, still read-only)

## Next: 2A
Island placement: per-monitor DPI, NOACTIVATE/TOOLWINDOW via ctypes (argtypes everywhere, GetLastError logging),
multi-monitor handling. Spike 0 result on the real machine decides PySide6 vs C# for heavy modules.

## Known issues / to verify on Windows
- Window is a plain frameless tool window, NOT an AppBar yet (2A/2B).
- Per-monitor DPI scale is hardcoded 1.0 in WindowsBackend (TODO 2A).
- Fullscreen detection is basic (may flag the desktop/shell window); refined in 2C.
- Transparent background on Windows (D3D11) unverified: if the pill has a black/white box, report it.
- `tools\restore_taskbar.cmd` untested on real Windows: test in the VM first.

## 1B results on real machine (Windows 11, D:\Desktop-tutorial)
- 21 passed. spike0 first run (70 MB, 0% CPU) is INVALID: QT_QPA_PLATFORM=offscreen leaked from test.cmd in the same cmd window. Re-measure after the fix.
- Fixed after: spurious "config changed on disk" at startup; dependency trimmed to PySide6-Essentials (smaller install).

## 1B things to verify on Windows
- `tools\spike0.cmd 30` : RAM <150 MB and idle CPU <1% (Linux headless gave 76 MB / 0.1%, not representative).
- Hold Shift while running `tools\run.cmd` : island shows CHẾ ĐỘ AN TOÀN, config not written.
- Edit `%LOCALAPPDATA%\DockIsland\config.json` while running (e.g. theme.mode = "light"): island updates live.
- `tools\diagnose.cmd` : zip appears in `%LOCALAPPDATA%\DockIsland`, no username inside.
- Vietnamese diacritics render in the expanded date line (click island).

## 1B verified on real machine
- Light/dark theme at start and live hot reload (delete/create config.json): OK. Safe mode (--safe): OK.
- Diagnose bundle: no username inside. Taskbar is auto-hidden by MyDockFinder here (work area == monitor): keep in mind for 2B.
- Exit (Ctrl+C) printed QML "of null" TypeErrors: fixed by closing the engine before Python objects (to verify on Windows).

## Lessons
- In .cmd files always use `setlocal`/`endlocal` around `set` (test.cmd leaked QT_QPA_PLATFORM=offscreen => invisible island).
- Fullscreen detection uses SHQueryUserNotificationState (QUNS 2/3/4); verified on real machine: Firefox fullscreen video => 2.

## Backlog
(empty)
