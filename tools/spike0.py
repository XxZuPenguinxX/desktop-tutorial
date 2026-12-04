r"""Spike 0: measure RAM and idle CPU of DockIsland. Run on the real machine.

Usage:  .venv\Scripts\python tools\spike0.py [seconds] [--fake]
Reports working-set RAM (MB) and average CPU% (of one core) while the island sits idle,
then again while it is expanded is NOT measured here (manual). Decides PySide6 vs C#.
"""
from __future__ import annotations

import subprocess
import sys
import time

import psutil

TARGET_RAM_MB = 150
TARGET_CPU_PCT = 1.0


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    seconds = int(args[0]) if args else 30
    cmd = [sys.executable, "-m", "dockisland"] + (["--fake"] if "--fake" in sys.argv else [])
    proc = subprocess.Popen(cmd)
    try:
        time.sleep(5)  # let it start and settle
        p = psutil.Process(proc.pid)
        kids = lambda: [p] + p.children(recursive=True)  # noqa: E731
        for k in kids():
            k.cpu_percent(None)
        samples = []
        t_end = time.time() + seconds
        while time.time() < t_end and proc.poll() is None:
            time.sleep(1)
            cpu = sum(k.cpu_percent(None) for k in kids())
            rss = sum(k.memory_info().rss for k in kids()) / 1e6
            try:
                uss = sum(k.memory_full_info().uss for k in kids()) / 1e6   # private memory, closer to the real cost
            except (psutil.AccessDenied, AttributeError):
                uss = 0.0
            samples.append((cpu, rss, uss))
        if not samples:
            print("process exited early; see logs")
            return 1
        cpu_avg = sum(s[0] for s in samples) / len(samples)
        rss_max = max(s[1] for s in samples)
        uss_max = max(s[2] for s in samples)
        print(f"samples={len(samples)}  RAM(working set) max={rss_max:.0f} MB  RAM(private) max={uss_max:.0f} MB  "
              f"CPU avg={cpu_avg:.2f}% (one core)")
        print(f"RAM target <{TARGET_RAM_MB} MB: {'OK' if rss_max < TARGET_RAM_MB else 'OVER'}")
        print(f"CPU target <{TARGET_CPU_PCT}%: {'OK' if cpu_avg < TARGET_CPU_PCT else 'OVER'}")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
