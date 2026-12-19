"""The app's APK library: APK files kept in library/, installable on any phone."""
import json
import os
import shutil
import struct
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, Signal

from . import adb

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIBRARY_DIR = os.path.join(ROOT, "library")
SETTINGS_FILE = os.path.join(ROOT, "settings.json")


def load_settings():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_settings(data):
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def apk_info(path):
    """(package, versionName) read from the APK's binary AndroidManifest.xml."""
    try:
        with zipfile.ZipFile(path) as z:
            data = z.read("AndroidManifest.xml")
        return _manifest_attrs(data)
    except (OSError, KeyError, zipfile.BadZipFile, struct.error, IndexError):
        return None, None


def _manifest_attrs(data):
    strings = []
    pos = 8
    while pos < len(data):
        ctype, hsize, size = struct.unpack_from("<HHI", data, pos)
        if ctype == 0x0001:  # string pool
            count, _, flags, start = struct.unpack_from("<IIII", data, pos + 8)
            utf8 = flags & 0x100
            for i in range(count):
                off = pos + start + struct.unpack_from("<I", data, pos + hsize + i * 4)[0]
                strings.append(_pool_string(data, off, utf8))
        elif ctype == 0x0102:  # start element
            name = struct.unpack_from("<I", data, pos + 20)[0]
            if strings[name] == "manifest":
                attr_start, attr_size, attr_count = struct.unpack_from("<HHH", data, pos + 24)
                found = {}
                for i in range(attr_count):
                    a = pos + hsize + attr_start + i * attr_size
                    _, aname, raw = struct.unpack_from("<III", data, a)
                    if raw != 0xFFFFFFFF:
                        found[strings[aname]] = strings[raw]
                return found.get("package"), found.get("versionName")
        pos += size
    return None, None


def _pool_string(data, off, utf8):
    if utf8:
        off += 2 if data[off] & 0x80 else 1           # character count
        n = data[off]
        if n & 0x80:
            n = ((n & 0x7F) << 8) | data[off + 1]
            off += 2
        else:
            off += 1
        return data[off:off + n].decode("utf-8", "replace")
    n = struct.unpack_from("<H", data, off)[0]
    if n & 0x8000:
        n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", data, off + 2)[0]
        off += 4
    else:
        off += 2
    return data[off:off + n * 2].decode("utf-16-le", "replace")


class Library(QObject):
    """APK files in library/ plus an index of their package names."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        os.makedirs(LIBRARY_DIR, exist_ok=True)
        self._index_file = os.path.join(LIBRARY_DIR, "index.json")
        try:
            with open(self._index_file, encoding="utf-8") as f:
                self.index = json.load(f)
        except (OSError, ValueError):
            self.index = {}
        for name in os.listdir(LIBRARY_DIR):  # pick up APKs dropped into the folder by hand
            if name.lower().endswith(".apk") and name not in self.index:
                self._index(name)
        for name in list(self.index):
            if not os.path.isfile(self.path(name)):
                del self.index[name]
        self._save()

    def _index(self, name):
        pkg, ver = apk_info(self.path(name))
        self.index[name] = {"package": pkg, "version": ver}

    def _save(self):
        with open(self._index_file, "w", encoding="utf-8") as f:
            json.dump(self.index, f, indent=2)

    def path(self, name):
        return os.path.join(LIBRARY_DIR, name)

    def items(self):
        return sorted(self.index.items(), key=lambda kv: kv[0].lower())

    def add(self, src):
        name = os.path.basename(src)
        if os.path.abspath(src) != os.path.abspath(self.path(name)):
            shutil.copy2(src, self.path(name))
        self._index(name)
        self._save()
        self.changed.emit()
        return name

    def remove(self, name):
        try:
            os.remove(self.path(name))
        except OSError:
            pass
        self.index.pop(name, None)
        self._save()
        self.changed.emit()


class Installer(QObject):
    """Installs library APKs on phones in the background, a few at a time."""
    progress = Signal(str)

    def __init__(self, library, workers=4):
        super().__init__()
        self.library = library
        self._pool = ThreadPoolExecutor(max_workers=workers)
        self._lock = threading.Lock()
        self._pending = 0
        self._failed = 0

    def install(self, names, serials):
        jobs = [(n, s) for s in serials for n in names]
        if jobs:
            self._track(len(jobs))
        for n, s in jobs:
            self._pool.submit(self._install_one, n, s)

    def sync(self, serials):
        """Install every library APK each phone does not already have."""
        for s in serials:
            self._pool.submit(self._sync_one, s)

    def _sync_one(self, serial):
        for _ in range(90):  # wait for the phone to finish booting
            if adb.boot_completed(serial):
                break
            threading.Event().wait(2)
        _, out = adb.run("shell", "pm", "list", "packages", serial=serial)
        have = {line.split(":", 1)[1].strip() for line in out.splitlines() if line.startswith("package:")}
        missing = [n for n, info in self.library.items() if info.get("package") not in have]
        self.install(missing, [serial])

    def _install_one(self, name, serial):
        code, out = adb.run("install", "-r", "-g", self.library.path(name), serial=serial, timeout=600)
        ok = code == 0 and "Success" in out
        with self._lock:
            self._pending -= 1
            self._failed += 0 if ok else 1
            left, failed = self._pending, self._failed
        msg = f"{name} → {serial}: {'installed' if ok else 'FAILED ' + out.strip().splitlines()[-1][:80] if out.strip() else 'FAILED'}"
        if left == 0:
            msg += f"   (all installs done{', ' + str(failed) + ' failed' if failed else ''})"
            with self._lock:
                self._failed = 0
        self.progress.emit(msg)

    def _track(self, n):
        with self._lock:
            self._pending += n
        self.progress.emit(f"Installing… {self._pending} job(s) queued")
