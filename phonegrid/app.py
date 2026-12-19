"""Phone Grid: view and control many Android phones in one gapless grid."""
import argparse
import math
import sys
import threading
from collections import Counter

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QApplication, QLabel, QMessageBox, QMainWindow, QSizePolicy,
                               QToolBar, QWidget)

from . import adb, emulators
from .library import Installer, Library, load_settings, save_settings
from .phone import (ACTION_DOWN, ACTION_MOVE, ACTION_UP, KEY_APP_SWITCH, KEY_BACK, KEY_HOME,
                    Phone)

DEFAULT_ASPECT = 9 / 19.5

# Qt key -> Android keycode for keys that are not plain text
KEYMAP = {
    Qt.Key.Key_Return: 66, Qt.Key.Key_Enter: 66, Qt.Key.Key_Backspace: 67,
    Qt.Key.Key_Delete: 112, Qt.Key.Key_Tab: 61, Qt.Key.Key_Escape: KEY_BACK,
    Qt.Key.Key_Up: 19, Qt.Key.Key_Down: 20, Qt.Key.Key_Left: 21, Qt.Key.Key_Right: 22,
    Qt.Key.Key_Home: KEY_HOME, Qt.Key.Key_PageUp: 92, Qt.Key.Key_PageDown: 93,
}


def grid_layout(n, width, height, aspect):
    """Pick the column count that gives the largest tiles.

    Returns (cols, rows, tile_w, tile_h). Tiles share the phone aspect ratio
    so they sit edge to edge with no gaps between screens.
    """
    n = max(n, 1)
    best = (1, n, 0, 0)
    for cols in range(1, n + 1):
        rows = math.ceil(n / cols)
        max_th = int(height / rows)
        # widest tile whose rounded height still fits; stable when the view already equals the grid
        tw = min(int(width / cols), int((max_th + 1) * aspect))
        while tw > 1 and int(tw / aspect) > max_th:
            tw -= 1
        th = int(tw / aspect)
        if tw > best[2]:
            best = (cols, rows, tw, th)
    return best


class DeviceWatcher(QThread):
    """Polls `adb devices` and reports the online serials."""
    changed = Signal(list)

    def run(self):
        last = None
        while not self.isInterruptionRequested():
            serials = sorted(adb.devices())
            if serials != last:
                last = serials
                self.changed.emit(serials)
            self.msleep(2000)


class GridView(QWidget):
    selectionChanged = Signal()

    def __init__(self):
        super().__init__()
        self.phones = []          # ordered list of Phone / DemoPhone
        self.selected = set()     # serials whose circle is filled
        self.all_mode = False     # True: every touch goes to every phone
        self.active = None        # serial last interacted with (keyboard target)
        self._drag = None         # (tile_index, [targets]) while mouse is down
        self._layout = (1, 1, 0, 0, 0, 0)
        self._seen = {}
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(False)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        timer = QTimer(self)
        timer.timeout.connect(self._refresh)
        timer.start(33)

    # ---------- layout ----------

    def aspect(self):
        sizes = [p.frame_size for p in self.phones if p.frame_size[0] and p.frame_size[1]]
        if not sizes:
            return DEFAULT_ASPECT
        # orientation-normalised most common size, so one odd phone does not reshape the grid
        w, h = Counter(sizes).most_common(1)[0][0]
        return w / h

    def relayout(self):
        n = len(self.phones)
        cols, rows, tw, th = grid_layout(n, self.width(), self.height(), self.aspect())
        x0 = (self.width() - cols * tw) // 2
        y0 = (self.height() - rows * th) // 2
        self._layout = (cols, rows, tw, th, x0, y0)
        dpr = self.devicePixelRatioF()
        for i in range(n):
            r = self.image_rect(i)
            self.phones[i].target_size = (int(r.width() * dpr), int(r.height() * dpr))
        self.update()

    def grid_size(self):
        cols, rows, tw, th, _, _ = self._layout
        return QSize(cols * tw, rows * th)

    def tile_rect(self, i):
        cols, _, tw, th, x0, y0 = self._layout
        return QRect(x0 + (i % cols) * tw, y0 + (i // cols) * th, tw, th)

    def image_rect(self, i):
        """Where the phone image sits inside its tile (letterboxed only if its aspect differs)."""
        cell = self.tile_rect(i)
        fw, fh = self.phones[i].frame_size
        if not fw or not fh:
            return cell
        if abs((fw / fh) / (cell.width() / max(1, cell.height())) - 1) < 0.03:
            return cell  # same shape: fill the tile exactly so neighbours touch
        scale = min(cell.width() / fw, cell.height() / fh)
        w, h = round(fw * scale), round(fh * scale)
        return QRect(cell.x() + (cell.width() - w) // 2, cell.y() + (cell.height() - h) // 2, w, h)

    def circle(self, i):
        cell = self.tile_rect(i)
        r = max(7.0, min(13.0, cell.width() * 0.05))
        return QPointF(cell.x() + r + 6, cell.y() + r + 6), r

    def tile_at(self, pos):
        for i in range(len(self.phones)):
            if self.tile_rect(i).contains(pos):
                return i
        return None

    def resizeEvent(self, e):
        self.relayout()

    # ---------- phones ----------

    def set_phones(self, phones):
        self.phones = phones
        live = {p.serial for p in phones}
        self.selected &= live
        if self.active not in live:
            self.active = phones[0].serial if phones else None
        self.relayout()
        self.selectionChanged.emit()

    def _refresh(self):
        dirty = False
        for p in self.phones:
            if hasattr(p, "tick"):
                p.tick()
            key = (p.version, p.status, p.frame_size)
            if self._seen.get(p.serial) != key:
                if self._seen.get(p.serial, (0, 0, None))[2] != p.frame_size:
                    self.relayout()
                self._seen[p.serial] = key
                dirty = True
        if dirty:
            self.update()

    def targets_for(self, serial):
        """Phones that should receive an input aimed at `serial`."""
        if self.all_mode:
            return list(self.phones)
        if serial in self.selected:
            return [p for p in self.phones if p.serial in self.selected]
        return [p for p in self.phones if p.serial == serial]

    def toolbar_targets(self):
        if self.all_mode:
            return list(self.phones)
        if self.selected:
            return [p for p in self.phones if p.serial in self.selected]
        return [p for p in self.phones if p.serial == self.active]

    # ---------- painting ----------

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), Qt.GlobalColor.black)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if not self.phones:
            p.setPen(QColor(150, 150, 150))
            msg = ("Waiting for phones…\nStart emulators with scripts\\launch_phones.ps1"
                   if adb.ADB else "adb not found — run scripts\\setup.ps1 first")
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, msg)
            return
        small = QFont("Segoe UI", 9)
        for i, ph in enumerate(self.phones):
            cell = self.tile_rect(i)
            if ph.image is not None:
                p.drawImage(QRectF(self.image_rect(i)), ph.image)
            else:
                p.fillRect(cell, QColor(24, 24, 24))
            if ph.status:
                p.setFont(small)
                p.setPen(QColor(170, 170, 170))
                p.drawText(cell, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                           f"{ph.serial}\n{ph.status}")
            synced = self.all_mode or ph.serial in self.selected
            if synced:  # inner outline, drawn inside the tile so it adds no gap
                p.setPen(QPen(QColor(0, 160, 255, 200), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(QRectF(cell).adjusted(1, 1, -1, -1))
            if not self.all_mode:
                self._paint_circle(p, i, ph.serial in self.selected)

    def _paint_circle(self, p, i, on):
        c, r = self.circle(i)
        if on:  # solid black, with a white halo so it reads on dark screens
            p.setPen(QPen(QColor(255, 255, 255, 220), 2))
            p.setBrush(QColor(0, 0, 0))
        else:  # empty white circle with a dark outline
            p.setPen(QPen(QColor(40, 40, 40), 2))
            p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(c, r, r)

    # ---------- input ----------

    def _norm(self, i, pos):
        r = self.image_rect(i)
        return ((pos.x() - r.x()) / max(1, r.width()), (pos.y() - r.y()) / max(1, r.height()))

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        pos = e.position()
        i = self.tile_at(pos.toPoint())
        if i is None:
            return
        serial = self.phones[i].serial
        if not self.all_mode:
            c, r = self.circle(i)
            if (pos.x() - c.x()) ** 2 + (pos.y() - c.y()) ** 2 <= (r + 4) ** 2:
                self.selected ^= {serial}
                self.selectionChanged.emit()
                self.update()
                return
        self.active = serial
        targets = self.targets_for(serial)
        self._drag = (i, targets)
        nx, ny = self._norm(i, pos)
        for ph in targets:
            ph.touch(ACTION_DOWN, nx, ny)

    def mouseMoveEvent(self, e):
        if not self._drag:
            return
        i, targets = self._drag
        nx, ny = self._norm(i, e.position())
        for ph in targets:
            ph.touch(ACTION_MOVE, nx, ny)

    def mouseReleaseEvent(self, e):
        if not self._drag or e.button() != Qt.MouseButton.LeftButton:
            return
        i, targets = self._drag
        self._drag = None
        nx, ny = self._norm(i, e.position())
        for ph in targets:
            ph.touch(ACTION_UP, nx, ny)

    def wheelEvent(self, e):
        i = self.tile_at(e.position().toPoint())
        if i is None:
            return
        nx, ny = self._norm(i, e.position())
        d = e.angleDelta()
        for ph in self.targets_for(self.phones[i].serial):
            ph.scroll(nx, ny, d.x() / 120, d.y() / 120)

    def keyPressEvent(self, e):
        if not self.active:
            return
        targets = self.targets_for(self.active)
        code = KEYMAP.get(e.key())
        if code is not None:
            for ph in targets:
                ph.key(code)
        elif e.text() and e.text().isprintable():
            for ph in targets:
                ph.text(e.text())


class MainWindow(QMainWindow):
    def __init__(self, args):
        super().__init__()
        self.args = args
        self.setWindowTitle("Phone Grid")
        self.grid = GridView()
        self.setCentralWidget(self.grid)
        self.phones = {}
        self.removing = set()     # serials being shut down; kept off the grid until adb drops them
        self._serials = []
        self.settings = load_settings()
        self.library = Library()
        self.installer = Installer(self.library)
        self._build_toolbar()
        self.installer.progress.connect(self.status.setText)
        self.grid.selectionChanged.connect(self._update_status)
        self.resize(1280, 800)

        if args.demo:
            from .demo import DemoPhone
            phones = [DemoPhone(f"demo-{i + 1}", i) for i in range(args.demo)]
            self.phones = {p.serial: p for p in phones}
            self.grid.set_phones(phones)
        else:
            self.watcher = DeviceWatcher()
            self.watcher.changed.connect(self._devices_changed)
            self.watcher.start()

    def _build_toolbar(self):
        tb = QToolBar()
        tb.setMovable(False)
        tb.setStyleSheet("QToolBar{background:#1c1c1c;border:0;spacing:4px;padding:2px}"
                         "QToolButton{color:#ddd;padding:3px 8px;border-radius:3px}"
                         "QToolButton:hover{background:#333}"
                         "QToolButton:checked{background:#0a84ff;color:white}"
                         "QLabel{color:#999;padding:0 8px}")
        self.addToolBar(tb)

        self.mode = QAction("Individual Phones", self, checkable=True)
        self.mode.setToolTip("Toggle: touches go to every phone, or only to the phone you touch "
                             "plus any phones whose circle is filled")
        self.mode.toggled.connect(self._toggle_mode)
        tb.addAction(self.mode)
        tb.addSeparator()
        add = tb.addAction("＋", self._add_phone)
        add.setToolTip("Start another virtual phone")
        rem = tb.addAction("－", self._remove_phones)
        rem.setToolTip("Shut down the synced phones (filled circles), or the last phone you touched")
        tb.addSeparator()
        self.sel_all = tb.addAction("Select all", self._select_all)
        self.sel_none = tb.addAction("Clear", self._select_none)
        tb.addSeparator()
        tb.addAction("◁ Back", lambda: self._nav(KEY_BACK))
        tb.addAction("○ Home", lambda: self._nav(KEY_HOME))
        tb.addAction("▢ Recents", lambda: self._nav(KEY_APP_SWITCH))
        tb.addSeparator()
        tb.addAction("⚙ Settings", self._open_settings)
        tb.addAction("Fit window", self._fit_window)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)
        self.status = QLabel()
        tb.addWidget(self.status)
        self._update_status()

    def _toggle_mode(self, on):
        self.grid.all_mode = on
        self.mode.setText("All Phones" if on else "Individual Phones")
        self.sel_all.setEnabled(not on)
        self.sel_none.setEnabled(not on)
        self._update_status()
        self.grid.update()

    def _select_all(self):
        self.grid.selected = {p.serial for p in self.grid.phones}
        self.grid.selectionChanged.emit()
        self.grid.update()

    def _select_none(self):
        self.grid.selected = set()
        self.grid.selectionChanged.emit()
        self.grid.update()

    def _update_status(self):
        n = len(self.grid.phones)
        synced = n if self.grid.all_mode else len(self.grid.selected)
        self.status.setText(f"{n} phones · {synced} synced")

    def _nav(self, keycode):
        for ph in self.grid.toolbar_targets():
            ph.key(keycode)

    def _fit_window(self):
        """Shrink/grow the window so the grid fills it exactly (no black border)."""
        g = self.grid.grid_size()
        dw, dh = g.width() - self.grid.width(), g.height() - self.grid.height()
        self.resize(self.width() + dw, self.height() + dh)

    def _add_phone(self):
        if self.args.demo:
            from .demo import DemoPhone
            i = len(self.phones)
            ph = DemoPhone(f"demo-{i + 1}", i)
            while ph.serial in self.phones:
                i += 1
                ph = DemoPhone(f"demo-{i + 1}", i)
            self.phones[ph.serial] = ph
            self.grid.set_phones(list(self.phones.values()))
            self._update_status()
            return
        try:
            serial = emulators.start(memory_mb=self.settings.get("phone_memory_mb", 2048),
                                     gpu=self.settings.get("gpu", "auto"),
                                     reserved=[int(x.split("-")[1]) for x in self.removing
                                               if x.startswith("emulator-")])
        except RuntimeError as e:
            QMessageBox.warning(self, "Can't add a phone", str(e))
            return
        self.status.setText(f"Starting {serial}… (appears when booted, about 30–90 s)")

    def _remove_phones(self, confirm=True):
        targets = [p.serial for p in self.grid.toolbar_targets()]
        if not targets:
            return
        if confirm:
            names = ", ".join(targets[:6]) + (" …" if len(targets) > 6 else "")
            ok = QMessageBox.question(self, "Remove phones",
                                      f"Shut down {len(targets)} phone(s) and remove them "
                                      f"from the grid?\n\n{names}")
            if ok != QMessageBox.StandardButton.Yes:
                return
        for s in targets:
            ph = self.phones.pop(s, None)
            if ph:
                ph.stop()
            self.grid.selected.discard(s)
            if not self.args.demo:
                self.removing.add(s)
                threading.Thread(target=emulators.stop, args=(s,), daemon=True).start()
        self.grid.set_phones([self.phones[s] for s in self._order() if s in self.phones])
        self._update_status()

    def _order(self):
        return self._serials if not self.args.demo else list(self.phones)

    def _open_settings(self):
        from .settings import SettingsDialog
        SettingsDialog(self).exec()

    def save_settings(self):
        save_settings(self.settings)

    def _devices_changed(self, serials):
        self.removing &= set(serials)            # gone from adb: shutdown finished
        serials = [s for s in serials if s not in self.removing]
        self._serials = serials
        for s in list(self.phones):
            if s not in serials:
                self.phones.pop(s).stop()
        new = [s for s in serials if s not in self.phones]
        for s in serials:
            if s not in self.phones:
                ph = Phone(s, max_size=self.args.max_size, bit_rate=self.args.bitrate,
                           max_fps=self.args.fps)
                self.phones[s] = ph
                ph.start()
        self.grid.set_phones([self.phones[s] for s in serials])
        if new and self.settings.get("auto_sync", True):
            self.installer.sync(new)

    def closeEvent(self, e):
        if hasattr(self, "watcher"):
            self.watcher.requestInterruption()
            self.watcher.wait(3000)
        for ph in self.phones.values():
            ph.stop()
        super().closeEvent(e)


def main():
    ap = argparse.ArgumentParser(description="View and control many Android phones in a grid.")
    ap.add_argument("--demo", type=int, default=0, metavar="N",
                    help="show N fake phones instead of real devices")
    ap.add_argument("--max-size", type=int, default=720,
                    help="longest side of each phone's video stream (lower = lighter)")
    ap.add_argument("--bitrate", type=int, default=2_000_000, help="video bitrate per phone")
    ap.add_argument("--fps", type=int, default=30, help="max frames per second per phone")
    args = ap.parse_args()
    app = QApplication(sys.argv)
    w = MainWindow(args)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
