# One-time setup: Android SDK (adb + emulator + system image), the phone
# template AVD, the scrcpy server, and the Python packages.
# Run from the project folder:  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
param(
    [string]$SystemImage = "system-images;android-34;google_apis;x86_64",
    [string]$AvdName = "PhoneGrid",
    [string]$ScrcpyVersion = "3.3.1"
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # Windows PowerShell's download progress bar slows downloads a lot
$root = Split-Path -Parent $PSScriptRoot
$sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { Join-Path $env:LOCALAPPDATA "Android\Sdk" }
$tools = Join-Path $sdk "cmdline-tools\latest\bin"

# 1. Android command-line tools
if (-not (Test-Path (Join-Path $tools "sdkmanager.bat"))) {
    Write-Host "Downloading Android command-line tools..."
    New-Item -ItemType Directory -Force $sdk | Out-Null
    $zip = Join-Path $env:TEMP "cmdline-tools.zip"
    Invoke-WebRequest "https://dl.google.com/android/repository/commandlinetools-win-13114758_latest.zip" -OutFile $zip
    $tmp = Join-Path $env:TEMP "cmdline-tools-extract"
    if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
    Expand-Archive $zip $tmp
    New-Item -ItemType Directory -Force (Join-Path $sdk "cmdline-tools") | Out-Null
    Move-Item (Join-Path $tmp "cmdline-tools") (Join-Path $sdk "cmdline-tools\latest")
    Remove-Item $zip
}
$env:ANDROID_HOME = $sdk
[Environment]::SetEnvironmentVariable("ANDROID_HOME", $sdk, "User")

# 2. SDK packages (you will be asked to read and accept the Android SDK licences)
& "$tools\sdkmanager.bat" --licenses
& "$tools\sdkmanager.bat" "platform-tools" "emulator" $SystemImage

# 3. A small, light phone profile used as the template for every instance
$avdDir = Join-Path $env:USERPROFILE ".android\avd\$AvdName.avd"
if (-not (Test-Path $avdDir)) {
    "no" | & "$tools\avdmanager.bat" create avd -n $AvdName -k $SystemImage -d "pixel_6"
    $cfg = Join-Path $avdDir "config.ini"
    $lines = Get-Content $cfg | Where-Object { $_ -notmatch '^(hw\.lcd\.(width|height|density)|hw\.ramSize|disk\.dataPartition\.size|hw\.audioInput|hw\.camera\.(back|front))=' }
    $lines += "hw.lcd.width=540", "hw.lcd.height=1170", "hw.lcd.density=280", "hw.ramSize=2048",
              "disk.dataPartition.size=4G", "hw.audioInput=no", "hw.camera.back=none", "hw.camera.front=none"
    Set-Content -Path $cfg -Value $lines -Encoding ascii
}

# 4. scrcpy server (streams the screen and accepts touch input)
$vendor = Join-Path $root "vendor"
$jar = Join-Path $vendor "scrcpy-server-v$ScrcpyVersion"
if (-not (Test-Path $jar)) {
    New-Item -ItemType Directory -Force $vendor | Out-Null
    Invoke-WebRequest "https://github.com/Genymobile/scrcpy/releases/download/v$ScrcpyVersion/scrcpy-server-v$ScrcpyVersion" -OutFile $jar
}

# 5. Python packages in a local virtual environment
$venv = Join-Path $root ".venv"
if (-not (Test-Path $venv)) { py -m venv $venv }
& "$venv\Scripts\python.exe" -m pip install --upgrade pip
& "$venv\Scripts\python.exe" -m pip install -r (Join-Path $root "requirements.txt")

Write-Host ""
Write-Host "Setup done. Next:"
Write-Host "  scripts\launch_phones.ps1 -Count 10     # start 10 phones"
Write-Host "  run.bat                                  # open the grid"
