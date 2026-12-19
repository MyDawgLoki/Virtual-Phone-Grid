"""Live smoke test against running emulators: waits for every phone to stream,
then checks that synced key input reaches each phone. Saves tests/out/live*.png."""
import os
import sys
import time
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from phonegrid import adb
from phonegrid.app import MainWindow
from phonegrid.phone import ACTION_DOWN, ACTION_MOVE, ACTION_UP, KEY_HOME

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(out, exist_ok=True)
app = QApplication(sys.argv)
w = MainWindow(types.SimpleNamespace(demo=0, max_size=720, bitrate=2_000_000, fps=30))
w.resize(1280, 800)
w.show()
g = w.grid


def wait(ms):
    """Pump Qt events while sleeping, so the phone threads get the GIL (QTest.qWait starves them)."""
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


deadline = time.time() + 300
while time.time() < deadline:
    wait(1000)
    ready = [p for p in g.phones if p.image is not None]
    print(f"\r{len(ready)}/{len(g.phones)} phones streaming  "
          + "  ".join(f"{p.serial}:{p.status or 'live'}" for p in g.phones), end="", flush=True)
    if g.phones and len(ready) == len(g.phones):
        break
print()
fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


check(g.phones and all(p.image is not None for p in g.phones),
      f"all {len(g.phones)} phones stream video")
g.grab().save(os.path.join(out, "live_start.png"))


def focus(serial):
    """Resumed activity (mCurrentFocus reads null while scrcpy is attached)."""
    _, o = adb.run("shell", "dumpsys", "activity", "activities", serial=serial)
    for line in o.splitlines():
        if "topResumedActivity" in line or "mResumedActivity" in line:
            return line.strip()
    return "(none)"


def show():
    for p in g.phones:
        print("   ", p.serial, focus(p.serial)[-70:])


def diff(a, b):
    """Mean per-pixel difference (0..255) between two QImages, on a coarse grid."""
    if a is None or b is None:
        return 255
    a, b = a.scaled(40, 80), b.scaled(40, 80)
    tot = 0
    for y in range(80):
        for x in range(40):
            ca, cb = a.pixelColor(x, y), b.pixelColor(x, y)
            tot += abs(ca.red() - cb.red()) + abs(ca.green() - cb.green()) + abs(ca.blue() - cb.blue())
    return tot / (40 * 80 * 3)


# Open Settings on every phone, then press Home once in All Phones mode.
for p in g.phones:
    adb.run("shell", "am", "start", "-a", "android.settings.SETTINGS", serial=p.serial)
wait(3000)
show()
check(all("settings" in focus(p.serial).lower() for p in g.phones), "Settings opened on every phone")
w.mode.setChecked(True)
w._nav(KEY_HOME)
wait(2500)
show()
check(all("launcher" in focus(p.serial).lower() for p in g.phones),
      "one Home press in All Phones mode returned every phone to the launcher")

# Synced swipe-down from the top (opens the notification shade) on every phone.
before = {p.serial: p.image for p in g.phones}
targets = g.targets_for(g.phones[0].serial)
for p in targets:
    p.touch(ACTION_DOWN, 0.5, 0.01)
for i in range(1, 11):
    wait(30)
    for p in targets:
        p.touch(ACTION_MOVE, 0.5, 0.01 + i * 0.06)
for p in targets:
    p.touch(ACTION_UP, 0.5, 0.61)
wait(2000)
g.grab().save(os.path.join(out, "live_swipe.png"))
changed = [diff(before[p.serial], p.image) for p in g.phones]
same = [diff(g.phones[0].image, p.image) for p in g.phones[1:]]
print("    change per phone:", [round(c, 1) for c in changed], " difference between phones:", [round(d, 1) for d in same])
check(all(c > 15 for c in changed), "synced swipe changed every phone's screen")
check(all(d < 10 for d in same), "after the synced swipe all phones show the same screen")
w._nav(KEY_HOME)
wait(500)
w.close()
print(f"\n{len(fails)} failure(s). Screenshots in {out}")
sys.exit(1 if fails else 0)
