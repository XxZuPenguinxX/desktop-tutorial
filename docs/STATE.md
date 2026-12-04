# STATE (handoff between sessions)

## Done
- 2A: island placement (`placement.py`: pick_screen / compute_position / IslandPlacer, debounced re-place on screen
  add/remove/DPI change), config `island.monitor` ("primary" | "1".."n" left-to-right | screen name) and
  `island.top_margin` (px, default 8), Win32 via ctypes in `platform/windows/winapi.py` (argtypes/restype everywhere,
  GetLastError logged), `prepare_overlay_window` sets WS_EX_TOOLWINDOW + NOACTIVATE + TOPMOST (no taskbar/Alt-Tab entry,
  clicks do not steal focus), real per-monitor DPI scale (GetDpiForMonitor). 36 tests + 1 Windows-only smoke test.
- 1C: undo journal (`journal.py`, replayed at every start, before anything else, also in safe mode),
  `--simulate-crash`, faulthandler log, crash report file + dialog in a separate process (first exception only),
  tray menu (Báo lỗi / Khởi động lại / Chế độ an toàn / Thoát), report bundle + clipboard template,
  `tools\make_kill_shortcut.cmd`, `restore_taskbar.cmd` reads the journal, spike0 reports private RAM. 30 tests.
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

## Next: 2B
AppBar (reserve work area), watchdog with heartbeat, rescue hotkey, TaskbarCreated, crash-loop -> safe mode.
Test in the VM FIRST (can break taskbar/work area).

## Known issues / to verify on Windows
- Window is a plain frameless tool window, NOT an AppBar yet (2B).
- Fullscreen detection is basic (may flag the desktop/shell window); refined in 2C.
- Transparent background on Windows (D3D11) unverified: if the pill has a black/white box, report it.
- `tools\restore_taskbar.cmd` untested on real Windows: test in the VM first.

## 2A things to verify on Windows
- Log has `island placed on <screen> at (x,y) ... dpr=...` and `overlay: hwnd=... TOOLWINDOW=True NOACTIVATE=True TOPMOST=True`.
- Island centered at the top of the primary monitor (8 px margin); clicking it does NOT take focus from the active app (title bar of the app stays active); no taskbar button, not in Alt-Tab.
- Windows scaling 125%/150%: island keeps the same physical look, still centered, log dpr changes.
- VirtualBox second monitor: set `island.monitor` to "2" in config.json -> island moves live; unplug/disable it -> falls back to primary, no crash.
- Unverified: `setScreen` + `setGeometry` behaviour across mixed-DPI monitors (first real test).

## 1B results on real machine (Windows 11, D:\Desktop-tutorial)
- 21 passed. spike0 first run (70 MB, 0% CPU) is INVALID: QT_QPA_PLATFORM=offscreen leaked from test.cmd in the same cmd window. Re-measure after the fix.
- Fixed after: spurious "config changed on disk" at startup; dependency trimmed to PySide6-Essentials (smaller install).

## 1B things to verify on Windows
- `tools\spike0.cmd 30` : RAM <150 MB and idle CPU <1% (Linux headless gave 76 MB / 0.1%, not representative).
- Hold Shift while running `tools\run.cmd` : island shows CHẾ ĐỘ AN TOÀN, config not written.
- Edit `%LOCALAPPDATA%\DockIsland\config.json` while running (e.g. theme.mode = "light"): island updates live.
- `tools\diagnose.cmd` : zip appears in `%LOCALAPPDATA%\DockIsland`, no username inside.
- Vietnamese diacritics render in the expanded date line (click island).

## 1C things to verify on Windows
- Tray icon appears (may be under the ^ overflow); right-click menu has 4 items; Báo lỗi opens Explorer with the zip selected and puts a template on the clipboard.
- `.\tools\run.cmd --simulate-crash` twice: run 1 dies after 1.5 s; run 2 log shows "recovered 1 pending change(s)".
- `.venv\Scripts\python -m dockisland.crashdialog` shows the crash dialog (4 buttons, Vietnamese).
- `tools\make_kill_shortcut.cmd` creates "DockIsland Kill" on the Desktop; running it restarts Explorer (try in the VM first).
- `restore_taskbar.cmd` journal step is UNTESTED with real taskbar_autohide entries (those arrive in 2B/6B).

## 1B verified on real machine
- Light/dark theme at start and live hot reload (delete/create config.json): OK. Safe mode (--safe): OK.
- Diagnose bundle: no username inside. Taskbar is auto-hidden by MyDockFinder here (work area == monitor): keep in mind for 2B.
- Exit (Ctrl+C) printed QML "of null" TypeErrors: fixed by closing the engine before Python objects (to verify on Windows).

## Lessons
- In .cmd files always use `setlocal`/`endlocal` around `set` (test.cmd leaked QT_QPA_PLATFORM=offscreen => invisible island).
- Fullscreen detection uses SHQueryUserNotificationState (QUNS 2/3/4); verified on real machine: Firefox fullscreen video => 2.

## Backlog
(empty)
