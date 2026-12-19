# Reports which parts of the setup are in place.
$root = Split-Path -Parent $PSScriptRoot
$sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { Join-Path $env:LOCALAPPDATA "Android\Sdk" }
$checks = [ordered]@{
    "cmdline-tools"   = Join-Path $sdk "cmdline-tools\latest\bin\sdkmanager.bat"
    "adb"             = Join-Path $sdk "platform-tools\adb.exe"
    "emulator"        = Join-Path $sdk "emulator\emulator.exe"
    "system image"    = Join-Path $sdk "system-images\android-34\google_apis\x86_64\system.img"
    "PhoneGrid AVD"   = Join-Path $env:USERPROFILE ".android\avd\PhoneGrid.avd\config.ini"
    "scrcpy server"   = Join-Path $root "vendor\scrcpy-server-v3.3.1"
    "python venv"     = Join-Path $root ".venv\Scripts\python.exe"
}
foreach ($k in $checks.Keys) {
    $ok = Test-Path $checks[$k]
    Write-Host ("{0,-15} {1}" -f $k, $(if ($ok) { "OK" } else { "MISSING" }))
}
$py = $checks["python venv"]
if (Test-Path $py) { & $py -c "import PySide6, av, numpy; print('python pkgs     OK', PySide6.__version__, av.__version__)" }
$emu = $checks["emulator"]
if (Test-Path $emu) { & $emu -accel-check }
