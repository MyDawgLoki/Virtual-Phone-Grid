# Phone Grid

View and control many Android phones (emulators, BlueStacks, or real devices
over adb) in one gapless grid, with synced touch input.

## Setup (once)

```
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

Installs the Android SDK (adb, emulator, an Android 14 image, ~3 GB), creates
a light `PhoneGrid` phone profile, downloads the scrcpy server, and installs
the Python packages into `.venv`. Hardware acceleration must be on: enable
**Windows Hypervisor Platform** in *Turn Windows features on or off*.

## Use

```
powershell -File scripts\launch_phones.ps1 -Count 10    # start 10 headless phones
run.bat                                                 # open the grid
run.bat --demo 24                                       # try the grid with fake phones
powershell -File scripts\launch_phones.ps1 -Stop        # shut all emulators down
```

Any device `adb devices` lists shows up automatically, so BlueStacks instances
work too (`adb connect 127.0.0.1:5555`).

## Controls

| | |
|---|---|
| **Individual Phones** (default) | A touch goes to the phone you touch. If that phone's circle is filled, it goes to every phone with a filled circle. |
| **All Phones** | Every touch, key and button goes to every phone. |
| Circle (top-left of each phone) | Click to fill (synced) or empty it. |
| Mouse drag / wheel | Swipe / scroll. |
| Keyboard | Typing goes to the last phone you touched (and its synced group). Esc = Back. |
| Back / Home / Recents, Install APK | Act on the synced phones, or the last-touched phone if none are synced. |
| Fit window | Resizes the window so the grid fills it edge to edge. |

## Sizing

Each emulator uses about 2 GB RAM and 2 CPU cores. A 32 GB / 32-thread PC
runs roughly 10–14 comfortably. One machine auto-detects at most 64 emulators.
For more phones, run emulators on extra machines and `adb connect` them.
Lower `--max-size` (e.g. `run.bat --max-size 480 --fps 15`) to make large
grids lighter.
