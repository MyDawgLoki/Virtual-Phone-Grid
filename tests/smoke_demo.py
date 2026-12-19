"""Off-screen smoke test: builds the grid with demo phones, checks layout and
input routing, and saves screenshots to tests/out/."""
import os
import sys
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from phonegrid.app import MainWindow

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(out, exist_ok=True)
app = QApplication(sys.argv)
args = types.SimpleNamespace(demo=12, max_size=720, bitrate=2_000_000, fps=30)
w = MainWindow(args)
w.resize(1280, 800)
w.show()
QTest.qWait(300)
g = w.grid
calls = {p.serial: [] for p in g.phones}
for p in g.phones:
    orig = p.touch
    p.touch = (lambda s, o: (lambda a, x, y: (calls[s].append(a), o(a, x, y))))(p.serial, orig)

fails = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


# gapless: neighbouring tiles share an edge exactly
r0, r1 = g.tile_rect(0), g.tile_rect(1)
check(r0.right() + 1 == r1.left() and r0.top() == r1.top(), "tiles 0 and 1 touch with no gap")
cols = g._layout[0]
r_below = g.tile_rect(cols)
check(r0.bottom() + 1 == r_below.top(), "rows touch with no gap")


def tap(i):
    c = g.tile_rect(i).center()
    QTest.mouseClick(g, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, c)


def toggle(i):
    c, _ = g.circle(i)
    QTest.mouseClick(g, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(int(c.x()), int(c.y())))


def reset():
    for v in calls.values():
        v.clear()


def touched():
    return {s for s, v in calls.items() if v}


s = [p.serial for p in g.phones]
tap(0)
check(touched() == {s[0]}, "individual: unselected phone gets only its own touch")
reset()
toggle(0); toggle(3); toggle(5)
check(g.selected == {s[0], s[3], s[5]}, "circles toggle selection")
check(not touched(), "clicking a circle sends no touch")
QTest.qWait(100)
w.grid.grab().save(os.path.join(out, "individual.png"))
tap(3)
check(touched() == {s[0], s[3], s[5]}, "touch on a selected phone mirrors to all selected")
check(all(calls[x] == [0, 1] for x in (s[0], s[3], s[5])), "mirrored touch is DOWN then UP")
reset()
tap(7)
check(touched() == {s[7]}, "touch on unselected phone stays individual")
reset()
toggle(3)
check(g.selected == {s[0], s[5]}, "clicking a filled circle clears it")
w.mode.setChecked(True)
check(w.mode.text() == "All Phones", "toolbar toggle switches to All Phones")
tap(2)
check(touched() == set(s), "All Phones: one touch reaches every phone")
QTest.qWait(100)
w.grid.grab().save(os.path.join(out, "all_mode.png"))
w.mode.setChecked(False)
check(w.mode.text() == "Individual Phones", "toolbar toggle switches back")
w._fit_window()
QTest.qWait(100)
gs = g.grid_size()
check(abs(g.width() - gs.width()) <= 1 and abs(g.height() - gs.height()) <= 1,
      f"Fit window removes the border (grid {gs.width()}x{gs.height()}, view {g.width()}x{g.height()})")
w.grid.grab().save(os.path.join(out, "fitted.png"))
n0 = len(g.phones)
w._add_phone()
check(len(g.phones) == n0 + 1, f"+ adds a phone ({n0} -> {len(g.phones)})")
g.selected = {g.phones[1].serial, g.phones[2].serial}
gone = set(g.selected)
w._remove_phones(confirm=False)
check(len(g.phones) == n0 - 1 and not gone & {p.serial for p in g.phones},
      f"- removes the synced phones ({n0 + 1} -> {len(g.phones)})")
g.selected = set()
g.active = g.phones[0].serial
w._remove_phones(confirm=False)
check(len(g.phones) == n0 - 2, "- with nothing synced removes the last-touched phone")
r0, r1 = g.tile_rect(0), g.tile_rect(1)
check(r0.right() + 1 == r1.left(), "grid stays gapless after removing phones")
from phonegrid.settings import SettingsDialog
d = SettingsDialog(w)
check(d.ram.value() >= 1024 and d.gpu.count() == 2, "Settings shows RAM and graphics options")
print(f"\n{len(fails)} failure(s). Screenshots in {out}")
sys.exit(1 if fails else 0)
