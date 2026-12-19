"""Fake phones for trying the grid without any emulator running."""
import colorsys
import time

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter

from .phone import ACTION_DOWN, ACTION_UP


class DemoPhone:
    def __init__(self, serial, index, size=(360, 780)):
        self.serial = serial
        self.status = ""
        self.frame_size = size
        self.target_size = None
        self.image = None
        self.version = 0
        self._hue = (index * 0.13) % 1.0
        self._dots = []        # recent touch points, normalised
        self._down = False
        self._typed = ""
        self._last = 0.0

    def start(self):
        pass

    def stop(self):
        pass

    def tick(self):
        """Redraw at ~15 fps so the grid has something moving."""
        now = time.time()
        if now - self._last < 1 / 15:
            return
        self._last = now
        w, h = self.target_size or self.frame_size
        w, h = max(2, w), max(2, h)
        img = QImage(w, h, QImage.Format.Format_RGB888)
        r, g, b = colorsys.hsv_to_rgb(self._hue, 0.45, 0.35)
        img.fill(QColor.fromRgbF(r, g, b))
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.GlobalColor.white)
        p.setFont(QFont("Segoe UI", max(8, h // 30)))
        p.drawText(img.rect().adjusted(0, h // 6, 0, 0), Qt.AlignmentFlag.AlignHCenter,
                   f"{self.serial}\n{time.strftime('%H:%M:%S')}\n{self._typed[-14:]}")
        for i, (x, y) in enumerate(self._dots[-40:]):
            p.setBrush(QColor(255, 255, 255, 60 + i * 4))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(x * w, y * h), w * 0.03, w * 0.03)
        p.end()
        self.image = img
        self.version += 1

    def touch(self, action, nx, ny):
        if action == ACTION_DOWN:
            self._dots = []
        if action != ACTION_UP:
            self._dots.append((nx, ny))

    def scroll(self, nx, ny, hscroll, vscroll):
        pass

    def key(self, keycode, meta=0):
        if keycode == 67:
            self._typed = self._typed[:-1]
        else:
            self._typed += f"[{keycode}]"

    def text(self, s):
        self._typed += s
