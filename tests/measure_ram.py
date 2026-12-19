"""Measure what one phone really costs: start one with the given settings, let it
settle, record the drop in free RAM and free commit, then shut it down.

    python tests\measure_ram.py --memory 1536 --gpu swiftshader_indirect
"""
import argparse
import ctypes
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from phonegrid import adb, emulators


def mem():
    class S(ctypes.Structure):
        _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("tp", ctypes.c_ulonglong),
                    ("ap", ctypes.c_ulonglong), ("tpf", ctypes.c_ulonglong), ("apf", ctypes.c_ulonglong),
                    ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("ae", ctypes.c_ulonglong)]
    s = S()
    s.l = ctypes.sizeof(s)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    return s.ap / 1024 ** 3, s.apf / 1024 ** 3


ap = argparse.ArgumentParser()
ap.add_argument("--memory", type=int, default=2048)
ap.add_argument("--gpu", default="auto")
ap.add_argument("--avd", default="PhoneGrid")
ap.add_argument("--settle", type=int, default=60)
ap.add_argument("--prop", action="append", default=[], help="Android boot property, e.g. ro.config.low_ram=true")
a = ap.parse_args()
emulators.AVD_NAME = a.avd

ram0, commit0 = mem()
extra = [x for p in a.prop for x in ("-prop", p)]
serial = emulators.start(memory_mb=a.memory, gpu=a.gpu, extra=extra)
t0 = time.time()
while time.time() - t0 < 240 and not adb.boot_completed(serial):
    time.sleep(3)
booted = adb.boot_completed(serial)
boot_s = time.time() - t0
time.sleep(a.settle)
ram1, commit1 = mem()
_, meminfo = adb.run("shell", "cat", "/proc/meminfo", serial=serial)
total = next((int(l.split()[1]) // 1024 for l in meminfo.splitlines() if l.startswith("MemTotal")), -1)
_, lowram = adb.run("shell", "getprop", "ro.config.low_ram", serial=serial)
import subprocess
port = serial.split("-")[1]
ps = ("Get-CimInstance Win32_Process -Filter \"Name like 'qemu-system%'\" | Where-Object { $_.CommandLine -match '-port\s+" + port + "(\s|$)' } | "
      "ForEach-Object { $p = Get-Process -Id $_.ProcessId; '{0:N2} {1:N2}' -f ($p.WorkingSet64/1GB), ($p.PrivateMemorySize64/1GB) }")
ws_priv = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True).stdout.split()
avail = next((int(l.split()[1]) // 1024 for l in meminfo.splitlines() if l.startswith("MemAvailable")), -1)
emulators.stop(serial)
print(f"{a.avd} memory={a.memory}MB gpu={a.gpu}: booted={booted} in {boot_s:.0f}s | "
      f"host RAM used {ram0 - ram1:.2f} GB | commit used {commit0 - commit1:.2f} GB | "
      f"free inside Android {avail} MB")
print(f"    Android sees {total} MB RAM, low_ram={lowram.strip() or 'unset'} | emulator process: "
      f"in RAM {ws_priv[0] if ws_priv else '?'} GB, private {ws_priv[1] if len(ws_priv) > 1 else '?'} GB")
