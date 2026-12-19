"""Live test of the Settings APK library against running emulators."""
import os
import sys
import time
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from PySide6.QtWidgets import QApplication

from phonegrid import adb
from phonegrid.app import MainWindow
from phonegrid.settings import SettingsDialog

APK = os.path.join(HERE, "fixtures", "phonegrid-test.apk")
PKG = "com.phonegrid.testapp"
out = os.path.join(HERE, "out")
os.makedirs(out, exist_ok=True)

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
app = QApplication(sys.argv)
w = MainWindow(types.SimpleNamespace(demo=0, max_size=720, bitrate=2_000_000, fps=30))
w.show()
msgs = []
w.installer.progress.connect(msgs.append)


def wait(ms):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def has(serial):
    _, o = adb.run("shell", "pm", "list", "packages", PKG, serial=serial)
    return f"package:{PKG}" in o


def wait_for(cond, secs):
    end = time.time() + secs
    while time.time() < end and not cond():
        wait(500)
    return cond()


fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


wait_for(lambda: bool(w.grid.phones), 30)
serials = [p.serial for p in w.grid.phones]
print("phones:", serials)
wait(3000)  # let the start-up library sync settle
for s in serials:
    adb.run("uninstall", PKG, serial=s)
check(not any(has(s) for s in serials), "test app starts uninstalled everywhere")

dlg = SettingsDialog(w)
dlg.auto.setChecked(True)
name = w.library.add(APK)
check(w.library.index[name]["package"] == PKG, "library reads the APK's package name")
check(dlg.list.count() >= 1, "Settings list shows the library APK")
dlg.show()
wait(200)
dlg.grab().save(os.path.join(out, "settings.png"))
dlg.close()

# what the dialog's Add button does when auto-sync is on
w.installer.install([name], serials)
check(wait_for(lambda: all(has(s) for s in serials), 120), f"APK installed on all {len(serials)} phones")

adb.run("uninstall", PKG, serial=serials[-1])
check(not has(serials[-1]), f"removed from {serials[-1]}")
w.installer.sync([serials[-1]])  # what happens when a phone (re)appears
check(wait_for(lambda: has(serials[-1]), 120), "library sync reinstalled it on that phone")

print("installer messages:")
for m in msgs[-4:]:
    print("   ", m)
for s in serials:
    adb.run("uninstall", PKG, serial=s)
w.library.remove(name)
w.close()
print(f"\n{len(fails)} failure(s)")
sys.exit(1 if fails else 0)
