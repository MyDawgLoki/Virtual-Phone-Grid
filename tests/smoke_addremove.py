"""Live test of the + and − buttons: removes the last phone, then adds one back
using the RAM / graphics given on the command line, and reports its real cost."""
import argparse
import os
import sys
import time
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from PySide6.QtWidgets import QApplication

from phonegrid import adb, emulators
from phonegrid.app import MainWindow

ap = argparse.ArgumentParser()
ap.add_argument("--memory", type=int, default=1536)
ap.add_argument("--gpu", default="swiftshader_indirect")
a = ap.parse_args()

app = QApplication(sys.argv)
w = MainWindow(types.SimpleNamespace(demo=0, max_size=720, bitrate=2_000_000, fps=30))
w.settings.update(phone_memory_mb=a.memory, gpu=a.gpu)   # in memory only; settings.json untouched
w.show()


def wait(ms):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def wait_for(cond, secs):
    end = time.time() + secs
    while time.time() < end and not cond():
        wait(500)
    return cond()


fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg, flush=True)
    if not cond:
        fails.append(msg)


def qemu_ports():
    import subprocess
    ps = ("Get-CimInstance Win32_Process -Filter \"Name like 'qemu-system%'\" | "
          "ForEach-Object { if ($_.CommandLine -match '-port\\s+(\\d+)') { $Matches[1] } }")
    o = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout
    return {f"emulator-{p.strip()}" for p in o.split()}


wait_for(lambda: len(w.grid.phones) > 0, 30)
before = [p.serial for p in w.grid.phones]
print("phones:", before, f"| free commit {emulators.free_commit_gb():.1f} GB")

victim = before[-1]
w.grid.selected = set()
w.grid.active = victim
c0 = emulators.free_commit_gb()
w._remove_phones(confirm=False)
check(victim not in [p.serial for p in w.grid.phones], f"− removed {victim} from the grid at once")
check(wait_for(lambda: victim not in adb.devices(all_states=True), 30), f"{victim} gone from adb")
check(wait_for(lambda: victim not in qemu_ports(), 20), f"{victim}'s emulator process is killed")
wait(3000)
c1 = emulators.free_commit_gb()
print(f"    memory released by −: {c1 - c0:.1f} GB (free commit {c1:.1f} GB)")

n_before = len(w.grid.phones)
remaining = [p.serial for p in w.grid.phones]
w._add_phone()
print("   ", w.status.text())
t0 = time.time()
ok = wait_for(lambda: len(w.grid.phones) == n_before + 1 and all(p.image is not None for p in w.grid.phones), 300)
check(ok, f"＋ started a phone that booted and is streaming in the grid ({time.time() - t0:.0f}s)")
wait(45000)  # let it settle before measuring
c2 = emulators.free_commit_gb()
new = [p.serial for p in w.grid.phones if p.serial not in remaining]  # a freed name can be reused
_, mi = adb.run("shell", "cat", "/proc/meminfo", serial=new[0]) if new else (1, "")
avail = next((int(l.split()[1]) // 1024 for l in mi.splitlines() if l.startswith("MemAvailable")), -1)
print(f"    new phone {new} at {a.memory} MB / {a.gpu}: costs {c1 - c2:.1f} GB of commit; "
      f"{avail} MB free inside Android")
w.close()
print(f"\n{len(fails)} failure(s)")
sys.exit(1 if fails else 0)
