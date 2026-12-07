# STATE (handoff between sessions)

## Done
- 2C: **fullscreen by events** (`platform/windows/winevents.py`, pure filter in `foreground.py`): SetWinEventHook for foreground
  change + minimize/restore, plus one location hook aimed at the foreground window's thread (F11 / video fullscreen resize the
  window in place). `Bridge.foreground_changed` -> one check 150 ms later (a burst = one check) -> a second look 1.3 s later.
  The island hides only after "fullscreen" has held 1.3 s (shell blips ~1 s), shows at once when it ends. The 1 s poll is now a
  5 s safety net; if the hooks cannot be installed (or raise) the bridge polls every 1 s like before. The root signal is still
  SHQueryUserNotificationState (no window-geometry guess: with the taskbar hidden, frameless maximized apps would count as games).
  **Power menu** (right-click island / tray -> "Nguồn"): Ngủ, Khóa máy, Khởi động lại..., Tắt máy..., Đăng xuất... (`power.py`,
  `backend.power_action`); the last three ask first (default "Hủy"), `shutdown.exe` is never forced (`/f`), sleep runs on its own
  thread (SetSuspendState returns only after wake-up). **Ctrl+C** no longer needs a polling timer (`sigwake.py`: wakeup socket +
  QSocketNotifier; falls back to a 1 s timer). Shutdown steps are each guarded so the AppBar is always released.
  Not in 2C (nothing to attach them to yet): global in-app hotkeys, async panel loading -> 3A+. Click-through mask: waiting for the click test.
- 2B: **watchdog** (`watchdog.py`, separate process, no Qt): the app sends a heartbeat every 2 s on its stdin; no heartbeat for
  `watchdog.hung_seconds` (default 20, min 10) = app frozen -> the watchdog ends it; end of the pipe / dead process = app gone;
  a PC sleep is not a hang (it re-arms when its own ticks are far apart). In every case it gives the AppBar space back and
  replays the undo journal; for hotkey/frozen it also shows a message. **AppBar** (`appbar.py` logic + `platform/windows/appbar.py`
  shell + `geometry.py`): owned by the watchdog, journal kind `appbar` recorded BEFORE registering, only on the monitor that
  holds the island, `island.mode` = `floating` (default, nothing reserved) | `fixed` (reserve `island.reserve_height` logical px at
  the top; fixed needs a live watchdog), tray checkbox "Dành chỗ cho island (AppBar)". Undo = ABM_REMOVE, then if the work area
  still looks like ours, `SPI_SETWORKAREA` by hand. **Rescue hotkey** `rescue.hotkey` (default Ctrl+Alt+Shift+F12, "" = off),
  held by the watchdog (retries every 5 s if the previous watchdog still has it). **TaskbarCreated**: the watchdog re-registers
  the appbar, the app re-applies the overlay style. **Resume / clock change** (WM_POWERBROADCAST, WM_TIMECHANGE) refresh the
  island (fixes the stale clock). **Crash loop** (`crashloop.py`, `run_history.json`): 3 starts in 5 min that never ended
  cleanly -> the next start is safe mode, once. `restore_taskbar.ps1` also undoes `appbar` entries. Test flags:
  `--simulate-hang`. Dev: `DOCKISLAND_FAKE_WATCHDOG=<file>` runs the watchdog with a fake OS layer.
- Review fixes (after 2A, from an external code review; each point was checked against the code first):
  emergency script rewritten as `tools/restore_taskbar.ps1` (no longer matches itself, never deletes the journal unless
  every entry was undone, `confirm` prompt for the shortcut, tested with real PowerShell in dry-run mode);
  single instance (`lock.py`, lock dies with the process, `dockisland.pid`, `--wait-for-instance` for Restart and the
  crash dialog, which now stops the crashed process first); journal under a cross-process lock + strict rewrite +
  `.corrupt` copy + BOM tolerant; config value ranges (enum / `#RRGGBB` / clamp, NaN rejected), cached `get()`,
  `.bak` never overwritten by a broken file, broken file kept as `.corrupt`, migration guard, BOM tolerant;
  bridge no longer polls everything every second (clock on the minute boundary, battery 15 s, fullscreen 1 s);
  restart keeps `--fake`; CI on windows-latest (`.github/workflows/tests.yml`). 72 tests (+1 Windows-only).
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
1. `git fetch`, then `git checkout phase-2c` and `git pull` (after the PRs are merged: `main`)
2. `tools\setup_dev.cmd` (creates .venv, installs deps)
3. `tools\test.cmd` (expect: all passed, 0 failed; CI shows 215 passed, 3 skipped)
4. `tools\run.cmd --fake` then `tools\run.cmd` (real Windows backend)

## Next: 3A
Media / now-playing panel (see the roadmap doc). Waiting on the user: 2B VM tests, 2C tests below, the click test beside the pill
(decides the `QWindow.setMask` work), repo rename, PR #2. Later: per-monitor fullscreen check (a game on monitor 2 hides the island on monitor 1 today).

## 2C things to verify on Windows (VM for the power menu, real machine for smoothness)
1. `tools\test.cmd`: all passed. `dockisland.log` has "foreground event hooks: on" after start.
2. YouTube in Chrome: the player's fullscreen button, then Esc; also F11. Island hides about 1.5 s after entering, shows at once on leaving.
3. Alt-Tab / open and maximize windows quickly: the island must not flicker. Log lines `fullscreen -> True/False (QUNS=.., class=.., title=..)` tell what happened.
4. A real game (fullscreen and borderless): island hides? If not, send the `fullscreen -> ...` log lines and the game name.
5. Idle: Task Manager shows python.exe at 0 % CPU with the island visible.
6. Right-click the island -> Nguồn: Khóa máy locks; Khởi động lại.../Tắt máy.../Đăng xuất... ask first (Hủy is the default; press it for each);
   test the real ones only in the VM. Ngủ: save your work first.
7. `tools\run.cmd` in cmd, press Ctrl+C: it must exit at once (under 1 s).

## 2B things to verify on Windows (VIRTUAL MACHINE FIRST)
Config file: `%LOCALAPPDATA%\DockIsland\config.json`. Logs: `...\DockIsland\logs\dockisland.log` and `watchdog.log`.
1. `tools\test.cmd`: all passed (the `test_win32_layer.py` tests run for real).
2. `tools\run.cmd`: island appears as before, a second `python` process (the watchdog) exists, `watchdog.log` says "rescue hotkey ... registered".
3. Tray -> "Dành chỗ cho island (AppBar)": maximize any window: it must stop BELOW the island strip (48 px); untick: windows use the full screen again.
4. Fixed mode on, then kill ONLY the app (`taskkill /f /im python.exe` kills both; to kill one use Task Manager -> Details): space is given back within ~2 s.
5. Fixed mode on, press Ctrl+Alt+Shift+F12: app ends, space back, message box appears.
6. Fixed mode on, `tools\run.cmd --simulate-hang`: after about 25 s the app is ended, space back, message box appears.
7. Fixed mode on, kill BOTH processes (`taskkill /f /im python.exe`): does the reserved strip stay? Then `tools\run.cmd` (start recovery) or `tools\restore_taskbar.cmd confirm` must fix it. UNVERIFIED whether Windows drops the appbar by itself.
8. Fixed mode on, restart Explorer (Task Manager -> Windows Explorer -> Restart): within ~3 s the strip is reserved again.
9. DPI 125%: strip is about 60 px physical; island still centered. Second monitor: set `island.monitor` to "2": the strip moves with it, the first monitor is free again.
10. Sleep/resume (VM: Machine -> Pause is not a sleep; use Windows sleep): clock correct after wake.
11. Crash loop: `tools\run.cmd --safe` is not a crash. To test: start and `taskkill /f /im python.exe` three times within 5 minutes, start again: island shows CHẾ ĐỘ AN TOÀN.

## Rules (do not break these)
- Journal: `record()` BEFORE the change, and if it raises, do NOT make the change. Undo handlers are idempotent
  (several actors may replay an entry). A failed undo keeps its entry; nobody deletes the whole file. Writers go through
  `Journal` (cross-process lock); the watchdog (2B) may read and undo, and clears through the same class.
- Only one DockIsland per user (`SingleInstance`). Anything that starts another copy must pass `--wait-for-instance`.
- MyDockFinder: this machine's taskbar is auto-hidden by MyDockFinder (work area == monitor). DockIsland must only
  journal/restore taskbar state it changed itself; if auto-hide is already on, treat it as managed by another tool and do not
  toggle it. `island.mode` stays `floating` by default; `fixed` next to MyDockFinder's own bar is UNTESTED (the shell stacks
  appbars on the same edge, ours should end up below theirs).
- Anything that changes system state must be journaled by the process that changes it, and every undo handler must work from
  the journal data alone (the watchdog, the next start and the restore script all run it).
- Power use: no 1 s polling for things that change rarely. Fullscreen is still polled each second until 2C (event hook).

## Known issues / to verify on Windows
- Changing `rescue.hotkey` or `watchdog.*` needs a restart (the watchdog reads them once at start); `island.mode` and `island.reserve_height` apply live.
- AppBar behaviour when the owning process is killed (does Explorer drop it?) is UNVERIFIED; the work-area fallback exists for it.
- Watchdog `show_message` uses a blocking MessageBox: the watchdog stays until the user clicks OK (everything is already released by then).
- Fullscreen: QUNS=2 appears for ~1 s whenever a window is activated/maximized (taskbar hidden by MyDockFinder), so the island hides only after 1.3 s of it (user's log of 2026-12-05). Events come from WinEvent hooks (2C); UNVERIFIED on a real desktop: delivery from elevated windows, F11 on the same window, borderless games. A game on another monitor hides the island too.
- Transparent background on Windows (D3D11) unverified: if the pill has a black/white box, report it.
- `restore_taskbar.ps1`: journal logic is tested (dry run); killing processes, the registry write and the Explorer restart
  are NOT tested on real Windows. Try it in the VM first: `tools\restore_taskbar.cmd confirm`, then with the app running.
- Transparent part of the 420x120 window may swallow clicks (D3D11 translucent windows are not always click-through). Test: click a browser tab strip / title bar just beside the pill, inside x 750..1170, y 8..128. If blocked: fix with `QWindow.setMask` (pill region) or a window sized to the pill.
- Clock after sleep/resume or a manual time change is refreshed by WM_POWERBROADCAST / WM_TIMECHANGE (2B; unverified on a real sleep).
- Windows-only code paths of `lock.py` (msvcrt) are exercised by CI on windows-latest, not locally.

## Review fixes: things to verify on Windows
- `tools\test.cmd`: 74 passed (84 with PowerShell 7 installed): the restore-script tests run against the real Windows PowerShell 5.1. CI on windows-latest is green (84 passed, Python 3.12 and 3.13) with the execution policy set to Restricted like a fresh Windows 11.
- Run `tools\run.cmd`, then in a second cmd window run it again, then `echo %ERRORLEVEL%`: the second exits at once with 3 and one island stays.
- Island right-click -> "Khởi động lại": exactly one island afterwards (the new copy waits for the old one to exit).
- In `%LOCALAPPDATA%\DockIsland\config.json` put `{"version":1,"theme":{"mode":"banana","accent":"red"}}`: island stays dark, log shows "is invalid, using default".
- VM only: `tools\restore_taskbar.cmd` while the island runs: island closes, Explorer restarts, journal untouched when empty.

## Self-audit (after 2A): fixed
- Huge integers in config.json (`island.top_margin: 999...9`) raised OverflowError at startup.
- Deeply nested journal JSON raised RecursionError (now treated as corrupt, copy kept).
- `sanitize`: case/forward-slash/escaped paths were missed; short user names ("a", "Zu") mangled ordinary words; double replacement when user is "user".
- Diagnose bundle aborted if the backend raised, and lacked faulthandler.log, crash reports, journal, config.corrupt.
- "Report a bug" Explorer command quoting (`/select,"path"` as one string).
- Lock file unopenable -> degrade instead of crashing at startup; `threading.excepthook` now reports worker-thread crashes; empty LOCALAPPDATA/XDG_STATE_HOME handled.
- Tests: `tests/test_hardening.py`. Known harmless leftovers: mypy typing noise in theme.py/placement.py, ruff style hints.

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
- `.\tools\run.cmd --simulate-crash` twice: run 1 dies after 1.5 s; since 2B the watchdog undoes the journal at once (`watchdog.log`: "undid 1 pending change(s)"); with `watchdog.enabled=false` run 2 logs "recovered 1 pending change(s)".
- `.venv\Scripts\python -m dockisland.crashdialog` shows the crash dialog (4 buttons, Vietnamese).
- `tools\make_kill_shortcut.cmd` creates "DockIsland Kill" on the Desktop; running it restarts Explorer (try in the VM first).
- `restore_taskbar.cmd` journal step is UNTESTED with real taskbar_autohide entries (those arrive in 2B/6B).

## 1B verified on real machine
- Light/dark theme at start and live hot reload (delete/create config.json): OK. Safe mode (--safe): OK.
- Diagnose bundle: no username inside. Taskbar is auto-hidden by MyDockFinder here (work area == monitor): keep in mind for 2B.
- Exit (Ctrl+C) printed QML "of null" TypeErrors: fixed by closing the engine before Python objects (to verify on Windows).

## Lessons
- A default Windows 11 refuses to run any .ps1 ("running scripts is disabled"). Always start scripts with `powershell -ExecutionPolicy Bypass -File`; CI sets the policy to Restricted so this stays tested.
- Windows PowerShell 5.1 returns a JSON array as ONE object (and unrolls a one-element array): flatten `ConvertFrom-Json` output, never pipe it into Where-Object.
- Test on the real thing: CI on windows-latest and the user's machine each found a bug the Linux tests could not.
- In .cmd files always use `setlocal`/`endlocal` around `set` (test.cmd leaked QT_QPA_PLATFORM=offscreen => invisible island).
- Fullscreen detection uses SHQueryUserNotificationState (QUNS 2/3/4); verified on real machine: Firefox fullscreen video => 2.

## Backlog
(empty)
