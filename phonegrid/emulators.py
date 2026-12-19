"""Start and stop emulator instances from inside the app (the + and − buttons)."""
import ctypes
import os
import subprocess
import time

from . import adb

AVD_NAME = "PhoneGrid"
FIRST_PORT, LAST_PORT = 5554, 5682   # the range adb auto-detects
OVERHEAD_GB = 2.5                     # emulator memory on top of the phone's own RAM
RESERVE_GB = 2.0                      # left free for Windows itself


def emulator_exe():
    sdk = os.environ.get("ANDROID_HOME") or os.path.join(os.environ.get("LOCALAPPDATA", ""), "Android", "Sdk")
    exe = os.path.join(sdk, "emulator", "emulator.exe" if os.name == "nt" else "emulator")
    return exe if os.path.isfile(exe) else None


def free_commit_gb():
    """Memory Windows can still promise to programs (RAM + page file). New emulators
    freeze at start-up instead of failing when this runs out."""
    if os.name != "nt":
        return float("inf")

    class MemStatus(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    st = MemStatus()
    st.dwLength = ctypes.sizeof(st)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
    return st.ullAvailPageFile / 1024 ** 3


def fits(memory_mb):
    """How many more phones of this size fit in memory right now."""
    return max(0, int((free_commit_gb() - RESERVE_GB) // (memory_mb / 1024 + OVERHEAD_GB)))


def _ports_in_use(extra=()):
    used = set(extra)
    for s in adb.devices(all_states=True):
        if s.startswith("emulator-"):
            used.add(int(s.split("-")[1]))
    return used


def start(memory_mb=2048, cores=2, gpu="auto", reserved=(), extra=()):
    """Start one headless phone. Returns its serial, or raises RuntimeError with a reason."""
    exe = emulator_exe()
    if not exe:
        raise RuntimeError("Emulator not installed — run scripts\\setup.ps1")
    if fits(memory_mb) < 1:
        raise RuntimeError(f"Not enough free memory for another {memory_mb} MB phone "
                           f"({free_commit_gb():.1f} GB free). Lower 'RAM per new phone' in Settings, "
                           "close apps, or enlarge the Windows page file.")
    used = _ports_in_use(reserved)
    port = next((p for p in range(FIRST_PORT, LAST_PORT + 1, 2) if p not in used), None)
    if port is None:
        raise RuntimeError("All 64 emulator ports are in use")
    args = [exe, "-avd", AVD_NAME, "-port", str(port), "-read-only", "-no-snapshot", "-no-audio",
            "-no-boot-anim", "-memory", str(memory_mb), "-cores", str(cores), "-gpu", gpu,
            "-no-window", *extra]
    flags = (adb.CREATE_NO_WINDOW | 0x00000200) if os.name == "nt" else 0  # + CREATE_NEW_PROCESS_GROUP
    # its own process group: phones keep running if the grid app is closed
    subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=flags)
    return f"emulator-{port}"


def stop(serial):
    """Shut a phone down: ask the emulator to exit, then kill its processes if it hangs.
    Non-emulator devices (BlueStacks, real phones over Wi-Fi) are disconnected instead."""
    if not serial.startswith("emulator-"):
        if ":" in serial:
            adb.run("disconnect", serial)
        return
    port = serial.split("-")[1]
    adb.run("emu", "kill", serial=serial, timeout=10)
    for _ in range(20):
        if serial not in adb.devices(all_states=True):
            break
        time.sleep(0.5)
    _kill_by_port(port)  # catches hung instances that ignore 'emu kill'


def _kill_by_port(port):
    if os.name != "nt":
        return
    ps = ("Get-CimInstance Win32_Process -Filter \"Name like 'qemu-system%' or Name='emulator.exe'\" | "
          f"Where-Object {{ $_.CommandLine -match '-port\\s+{port}(\\s|$)' }} | "
          "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=30,
                   creationflags=adb.CREATE_NO_WINDOW)
