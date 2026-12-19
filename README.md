<h1 align="center">Virtual Phone Grid</h1>

<p align="center">
  View and control many Android phones (emulators, BlueStacks or real devices over adb) in one gapless grid on Windows,
  with synced touch and keyboard input and a shared APK library.
</p>

<p align="center">
  <img alt="Platform" src="https://img.shields.io/badge/platform-Windows-7c5cff">
  <img alt="Python" src="https://img.shields.io/badge/Python-3-3776ab">
  <img alt="UI" src="https://img.shields.io/badge/UI-PySide6-41cd52">
  <img alt="Android" src="https://img.shields.io/badge/Android-adb%20%2B%20scrcpy%20server-3ddc84">
</p>

---

## What it is

Phone Grid shows every Android device that `adb devices` lists as a live screen in a single gapless grid. You can touch, swipe, scroll and type on one phone, on a chosen group of phones, or on all of them at once, and install apps from a built-in APK library.

It works with Android emulators started from its own lightweight phone template, with BlueStacks instances, and with real phones connected over adb.

## How it works

- **Screens come from the scrcpy server.** Each phone's screen is streamed through the scrcpy server over adb and decoded with PyAV, and touch, key and navigation events are sent back the same way.
- **Devices are found automatically.** A watcher polls adb, adds newly booted devices to the grid and removes devices that disappear. `adb connect 127.0.0.1:5555` adds a BlueStacks instance.
- **Emulators are headless and light.** The `PhoneGrid` template AVD uses a 540 x 1170 screen, 2 GB RAM, no audio and no cameras, and runs without its own window (`-no-window`), so only the grid shows the phones.
- **The interface is PySide6 (Qt).** Settings are stored in `settings.json` and library APKs in `library/`, both next to the app.

## Features

### Grid and input
- A gapless grid of live phone screens that updates as devices start and stop.
- **Individual Phones** (default): a touch goes to the phone you touch. If that phone's circle is filled, it goes to every phone with a filled circle.
- **All Phones**: every touch, key and button goes to every phone.
- The circle at the top-left of each phone fills (synced) or empties when clicked. **Select all** and **Clear** fill or empty every circle.
- Mouse drag swipes and the mouse wheel scrolls. Keyboard typing goes to the last phone you touched and its synced group; `Esc` is Back.
- A status label shows how many phones are in the grid and how many are synced.

### Toolbar
- **Individual Phones / All Phones** mode toggle.
- **+** starts another virtual phone; **-** shuts down the synced phones (or the last phone you touched) after a confirmation.
- **Back**, **Home** and **Recents** act on the synced phones, or the last-touched phone if none are synced.
- **Settings** and **Fit window**, which resizes the window so the grid fills it edge to edge.

### APK library
- **Add APK...** stores APKs with the app; the list shows each app's package name, version and size.
- **Install on synced phones** or **Install on all phones**.
- **Keep every phone in sync with the library**: new APKs and new phones install automatically.

### New phones
- **RAM per phone** and **Graphics** (your graphics card, or software rendering that is lighter on the GPU and heavier on the CPU) for phones started with **+**.
- The dialog estimates how many more phones fit in free memory at the chosen size.

### Command-line options

| Option | Default | What it does |
|---|---|---|
| `--demo N` | off | Show N fake phones instead of real devices |
| `--max-size` | 720 | Longest side of each phone's video stream (lower = lighter) |
| `--bitrate` | 2000000 | Video bitrate per phone |
| `--fps` | 30 | Maximum frames per second per phone |

## Requirements

- Windows with hardware acceleration enabled (**Windows Hypervisor Platform** in *Turn Windows features on or off*).
- Python 3 with `py` available.
- About 3 GB of downloads during setup (Android command-line tools, platform-tools, emulator and an Android 14 system image).
- Memory: each emulator uses about 2 GB RAM and 2 CPU cores. A 32 GB / 32-thread PC runs roughly 10 to 14 comfortably. One machine auto-detects at most 64 emulators; for more phones, run emulators on extra machines and `adb connect` them.

## Setup (once)

```powershell
git clone https://github.com/MyDawgLoki/Virtual-Phone-Grid.git
cd Virtual-Phone-Grid
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

`setup.ps1` installs the Android SDK (adb, emulator and an Android 14 image), creates the light `PhoneGrid` phone profile, downloads the scrcpy server and installs PySide6, av and numpy into `.venv`. You will be asked to accept the Android SDK licenses.

Check the setup at any time:

```powershell
powershell -File scripts\check.ps1
```

## How to use

```powershell
powershell -File scripts\launch_phones.ps1 -Count 10    # start 10 headless phones
run.bat                                                 # open the grid
run.bat --demo 24                                       # try the grid with fake phones
run.bat --max-size 480 --fps 15                         # lighter streams for large grids
powershell -File scripts\launch_phones.ps1 -Stop        # shut all emulators down
```

`launch_phones.ps1` accepts `-Count`, `-MemoryMB`, `-Cores`, `-Gpu` and `-ShowWindows`. It checks free memory first and starts fewer phones with a warning if they would not fit.

## Project layout

| Path | Contents |
| --- | --- |
| `phonegrid/app.py` | Main window, toolbar, grid and input modes |
| `phonegrid/phone.py` | Per-phone scrcpy stream, decoding and input |
| `phonegrid/adb.py`, `phonegrid/emulators.py` | adb helpers and starting/stopping emulators |
| `phonegrid/library.py`, `phonegrid/settings.py` | APK library, installer and Settings dialog |
| `phonegrid/demo.py` | Fake phones for `--demo` |
| `scripts/` | `setup.ps1`, `launch_phones.ps1` and `check.ps1` |
| `tests/` | Smoke tests, a RAM measurement and demo screenshots |
| `run.bat` | Starts the grid with the local virtual environment |

## Contributing

Virtual Phone Grid is open source, and you are welcome to fork it and create your own branches. Only the maintainer can commit to this repository directly. If you want a change included, open a pull request from your fork; nothing is merged without the maintainer's approval.
