"""Thin wrappers around the adb command-line tool."""
import os
import shutil
import subprocess

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def find_adb():
    """Locate adb: PATH first, then the usual Android SDK locations."""
    found = shutil.which("adb")
    if found:
        return found
    roots = [os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT")]
    if os.name == "nt":
        roots.append(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Android", "Sdk"))
    for root in filter(None, roots):
        exe = os.path.join(root, "platform-tools", "adb.exe" if os.name == "nt" else "adb")
        if os.path.isfile(exe):
            return exe
    return None


ADB = find_adb()


def run(*args, serial=None, timeout=30):
    """Run an adb command and return (returncode, stdout)."""
    if not ADB:
        return 1, "adb not found"
    cmd = [ADB] + (["-s", serial] if serial else []) + list(args)
    try:
        # adb output is UTF-8; the Windows default codepage would fail on it and return nothing
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, creationflags=CREATE_NO_WINDOW)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return 1, "timeout"


def popen(*args, serial=None):
    """Start a long-running adb command (used for the scrcpy server)."""
    cmd = [ADB] + (["-s", serial] if serial else []) + list(args)
    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)


def devices(all_states=False):
    """Serials of devices that are online ('device' state), or in any state."""
    code, out = run("devices")
    if code != 0:
        return []
    serials = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and (all_states or parts[1] == "device"):
            serials.append(parts[0])
    return serials


def boot_completed(serial):
    code, out = run("shell", "getprop", "sys.boot_completed", serial=serial, timeout=10)
    return code == 0 and out.strip() == "1"
