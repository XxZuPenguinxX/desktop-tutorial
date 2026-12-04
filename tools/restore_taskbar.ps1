# DockIsland emergency restore. Independent of the app: needs only Windows PowerShell.
# Run it through restore_taskbar.cmd. Options (any order):
#   autohide  also force taskbar auto-hide OFF
#   confirm   ask "y/N" first (used by the desktop shortcut so a double-click cannot do it by accident)
# Environment (for tests): DOCKISLAND_DATA_DIR overrides the data folder,
#   DOCKISLAND_RESTORE_DRYRUN=1 changes nothing outside the data folder (no kill, registry or Explorer).
#
# Rules this script follows (same as journal.py):
#  - it never deletes the journal unless EVERY entry was undone; failed or unknown entries stay;
#  - it never matches processes by loose text: it stops only python/dockisland processes started with "-m dockisland",
#    and never itself.

$ErrorActionPreference = 'Continue'
$opts = @($args | ForEach-Object { "$_".ToLowerInvariant() })
$dry = [bool]$env:DOCKISLAND_RESTORE_DRYRUN
if ($env:DOCKISLAND_DATA_DIR) { $dataDir = $env:DOCKISLAND_DATA_DIR } else { $dataDir = Join-Path $env:LOCALAPPDATA 'DockIsland' }
$journalPath = Join-Path $dataDir 'undo_journal.json'
$pidFile = Join-Path $dataDir 'dockisland.pid'
$regKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StuckRects3'
$cmdPattern = '-m\s+dockisland(\.\w+)?(\s|"|$)'
$nameWanted = '^(python|pythonw|dockisland)(\.exe)?$'

if ($opts -contains 'confirm') {
    $answer = Read-Host 'Stop DockIsland and restart Explorer? (y/N)'
    if ($answer -notmatch '^[yY]') { Write-Host 'Cancelled.'; exit 1 }
}

# ---- 1. stop DockIsland
Write-Host '[1/4] Stopping DockIsland processes...'
$ids = @{}
$me = $PID
$parentId = 0
try { $parentId = [int](Get-CimInstance Win32_Process -Filter "ProcessId=$me" -ErrorAction Stop).ParentProcessId } catch { }
try {
    foreach ($p in (Get-CimInstance Win32_Process -ErrorAction Stop)) {
        if ($p.ProcessId -eq $me -or $p.ProcessId -eq $parentId) { continue }
        if ($p.Name -match $nameWanted -and $p.CommandLine -and $p.CommandLine -match $cmdPattern) { $ids[[int]$p.ProcessId] = $p.Name }
    }
} catch { Write-Host "  could not list processes: $_" }
if (Test-Path $pidFile) {   # hint from the app; trusted only if that PID is still a python/dockisland process
    $txt = Get-Content -Path $pidFile -TotalCount 1 -ErrorAction SilentlyContinue
    if ("$txt".Trim() -match '^\d+$') {
        $pr = Get-Process -Id ([int]"$txt".Trim()) -ErrorAction SilentlyContinue
        if ($pr -and $pr.Id -ne $me -and $pr.Id -ne $parentId -and $pr.ProcessName -match $nameWanted) { $ids[[int]$pr.Id] = $pr.ProcessName }
    }
}
foreach ($id in @($ids.Keys)) {
    if ($dry) { Write-Host ("  (dry run) would stop " + $ids[$id] + " pid " + $id); continue }
    Write-Host ("  stopping " + $ids[$id] + " pid " + $id)
    Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
}
if ($ids.Count -eq 0) { Write-Host '  no DockIsland process found.' }

# ---- 2. journal
function Set-AutoHideByte([byte]$value) {
    if ($dry) { Write-Host "  (dry run) would set StuckRects3 Settings[8] = $value"; return }
    $v = (Get-ItemProperty -Path $regKey -ErrorAction Stop).Settings
    $v[8] = $value
    Set-ItemProperty -Path $regKey -Name Settings -Value $v -ErrorAction Stop
}

$exitCode = 0
if (Test-Path $journalPath) {
    Write-Host '[2/4] Undoing changes recorded in the journal...'
    $entries = @()
    $parsedOk = $true
    try {
        $raw = [System.IO.File]::ReadAllText($journalPath)
        $parsed = $raw | ConvertFrom-Json     # no extra pipeline stage: Windows PowerShell 5.1 emits a JSON array as ONE object
        foreach ($item in @($parsed)) {       # flatten whatever came back (array, single object, nested array, null)
            if ($item -is [System.Array]) { $entries += $item } elseif ($null -ne $item) { $entries += $item }
        }
    } catch {
        Write-Host "  journal is unreadable ($_). It is left untouched."
        $parsedOk = $false
    }
    $allHandled = $parsedOk
    for ($i = $entries.Count - 1; $i -ge 0; $i--) {      # newest first
        $e = $entries[$i]
        if ($e.kind -eq 'taskbar_autohide') {
            try {
                Set-AutoHideByte ([byte]$e.data.original)
                Write-Host ("  taskbar auto-hide state restored to " + $e.data.original)
            } catch {
                Write-Host "  FAILED to restore taskbar_autohide: $_"
                $allHandled = $false
            }
        } else {
            Write-Host ("  entry '" + $e.kind + "' is not handled by this script: kept for DockIsland to undo on its next start")
            $allHandled = $false
        }
    }
    if ($allHandled) {
        Remove-Item -Path $journalPath -Force -ErrorAction SilentlyContinue
        Write-Host '  journal cleared.'
    } else {
        Write-Host '  journal kept (some entries are not undone yet).'
        $exitCode = 2
    }
} else {
    Write-Host '[2/4] No journal found, nothing to undo.'
}

# ---- 3. optional: auto-hide off
if ($opts -contains 'autohide') {
    Write-Host '[3/4] Turning taskbar auto-hide off...'
    Write-Host '  Note: another taskbar tool (for example MyDockFinder) may switch it back on. Exit that tool first.'
    try {
        if ($dry) { Write-Host '  (dry run) would turn auto-hide off' }
        else {
            $v = (Get-ItemProperty -Path $regKey -ErrorAction Stop).Settings
            if ($v[8] -eq 3) { Set-AutoHideByte 2; Write-Host '  auto-hide turned off' } else { Write-Host '  auto-hide was already off' }
        }
    } catch { Write-Host "  FAILED: $_"; $exitCode = 2 }
} else {
    Write-Host '[3/4] Skipping auto-hide change (pass "autohide" to turn it off).'
}

# ---- 4. Explorer
if ($dry) {
    Write-Host '[4/4] (dry run) would restart Explorer.'
} else {
    Write-Host '[4/4] Restarting Explorer...'
    Stop-Process -Name explorer -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 3     # Windows normally restarts the shell by itself
    if (-not (Get-Process -Name explorer -ErrorAction SilentlyContinue)) { Start-Process explorer.exe }
}
Write-Host 'Done. If the taskbar is still wrong: Ctrl+Shift+Esc, File, Run new task, explorer.exe'
exit $exitCode
