"""Settings dialog: the APK library and how it reaches the phones."""
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout,
                               QLabel, QListWidget, QListWidgetItem, QPushButton, QSpinBox,
                               QVBoxLayout)


class SettingsDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.library = window.library
        self.setWindowTitle("Settings")
        self.resize(560, 460)
        self.setStyleSheet("QDialog{background:#1c1c1c;color:#ddd}QLabel{color:#ddd}"
                           "QListWidget{background:#111;color:#ddd;border:1px solid #333}"
                           "QListWidget::item:selected{background:#0a84ff;color:white}"
                           "QPushButton{background:#2a2a2a;color:#ddd;border:1px solid #3a3a3a;"
                           "padding:5px 10px;border-radius:3px}QPushButton:hover{background:#353535}"
                           "QPushButton:disabled{color:#666}QCheckBox{color:#ddd}"
                           "QSpinBox,QComboBox{background:#111;color:#ddd;border:1px solid #333;padding:3px}")

        title = QLabel("<b>APK library</b>")
        hint = QLabel("APKs added here are stored with the app. Install any of them on any phone.")
        hint.setStyleSheet("color:#999")
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.itemSelectionChanged.connect(self._update_buttons)

        add = QPushButton("Add APK…")
        add.clicked.connect(self._add)
        self.remove = QPushButton("Remove")
        self.remove.clicked.connect(self._remove)
        row1 = QHBoxLayout()
        row1.addWidget(add)
        row1.addWidget(self.remove)
        row1.addStretch()

        self.on_synced = QPushButton()
        self.on_synced.clicked.connect(lambda: self._install(self.win.grid.toolbar_targets()))
        self.on_all = QPushButton("Install on all phones")
        self.on_all.clicked.connect(lambda: self._install(self.win.grid.phones))
        row2 = QHBoxLayout()
        row2.addWidget(self.on_synced)
        row2.addWidget(self.on_all)
        row2.addStretch()

        self.auto = QCheckBox("Keep every phone in sync with the library "
                              "(new APKs and new phones install automatically)")
        self.auto.setChecked(self.win.settings.get("auto_sync", True))
        self.auto.toggled.connect(self._toggle_auto)

        self.status = QLabel()
        self.status.setStyleSheet("color:#999")
        self.status.setWordWrap(True)
        self.win.installer.progress.connect(self.status.setText)

        lay = QVBoxLayout(self)
        lay.addWidget(title)
        lay.addWidget(hint)
        lay.addWidget(self.list, 1)
        lay.addLayout(row1)
        lay.addLayout(row2)
        lay.addSpacing(6)
        lay.addWidget(self.auto)
        lay.addWidget(self.status)

        # ---- new phones (used by the + button) ----
        lay.addSpacing(10)
        lay.addWidget(QLabel("<b>New phones</b> (the ＋ button)"))
        self.ram = QSpinBox()
        self.ram.setRange(1024, 4096)
        self.ram.setSingleStep(256)
        self.ram.setSuffix(" MB")
        self.ram.setValue(self.win.settings.get("phone_memory_mb", 2048))
        self.ram.valueChanged.connect(lambda v: self._set("phone_memory_mb", v))
        self.gpu = QComboBox()
        self.gpu.addItem("Your graphics card (faster)", "auto")
        self.gpu.addItem("Software (lighter on GPU, more CPU)", "swiftshader_indirect")
        self.gpu.setCurrentIndex(max(0, self.gpu.findData(self.win.settings.get("gpu", "auto"))))
        self.gpu.currentIndexChanged.connect(lambda _: self._set("gpu", self.gpu.currentData()))
        row3 = QHBoxLayout()
        row3.addWidget(QLabel("RAM per phone"))
        row3.addWidget(self.ram)
        row3.addSpacing(16)
        row3.addWidget(QLabel("Graphics"))
        row3.addWidget(self.gpu)
        row3.addStretch()
        lay.addLayout(row3)
        self.fit = QLabel()
        self.fit.setStyleSheet("color:#999")
        lay.addWidget(self.fit)
        self._update_fit()

        self.library.changed.connect(self._fill)
        self._fill()

    def _fill(self):
        self.list.clear()
        for name, info in self.library.items():
            pkg = info.get("package") or "unknown package"
            ver = f"  v{info['version']}" if info.get("version") else ""
            size = os.path.getsize(self.library.path(name)) / 1e6
            item = QListWidgetItem(f"{name}\n    {pkg}{ver} · {size:.1f} MB")
            item.setData(Qt.ItemDataRole.UserRole, name)
            self.list.addItem(item)
        self._update_buttons()

    def _chosen(self):
        return [i.data(Qt.ItemDataRole.UserRole) for i in self.list.selectedItems()]

    def _update_buttons(self):
        n = len(self._chosen())
        targets = len(self.win.grid.toolbar_targets())
        self.remove.setEnabled(n > 0)
        self.on_synced.setText(f"Install on synced phones ({targets})")
        self.on_synced.setEnabled(n > 0 and targets > 0 and not self.win.args.demo)
        self.on_all.setEnabled(n > 0 and bool(self.win.grid.phones) and not self.win.args.demo)

    def _add(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Add APKs to the library", "",
                                                "Android apps (*.apk)")
        added = [self.library.add(p) for p in paths]
        if added and self.auto.isChecked() and not self.win.args.demo:
            self.win.installer.install(added, [p.serial for p in self.win.grid.phones])

    def _remove(self):
        for name in self._chosen():
            self.library.remove(name)

    def _install(self, phones):
        self.win.installer.install(self._chosen(), [p.serial for p in phones])

    def _set(self, key, value):
        self.win.settings[key] = value
        self.win.save_settings()
        self._update_fit()

    def _update_fit(self):
        from . import emulators
        n = emulators.fits(self.ram.value())
        self.fit.setText(f"Memory free right now for about {n} more phone(s) at this size. "
                         "Applies to phones started from now on.")

    def _toggle_auto(self, on):
        self.win.settings["auto_sync"] = on
        self.win.save_settings()
        if on and not self.win.args.demo:
            self.win.installer.sync([p.serial for p in self.win.grid.phones])
