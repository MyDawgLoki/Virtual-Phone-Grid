# Start N headless phone instances from the PhoneGrid template AVD.
# The grid app finds them automatically through adb.
#   scripts\launch_phones.ps1 -Count 10
#   scripts\launch_phones.ps1 -Stop
param(
    [int]$Count = 4,
    [string]$AvdName = "PhoneGrid",
    [int]$MemoryMB = 2048,
    [int]$Cores = 2,
    [string]$Gpu = "auto",
    [switch]$ShowWindows,
    [switch]$Stop
)
$sdk = if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { Join-Path $env:LOCALAPPDATA "Android\Sdk" }
$emulator = Join-Path $sdk "emulator\emulator.exe"
$adb = Join-Path $sdk "platform-tools\adb.exe"

if ($Stop) {
    & $adb devices | Select-String "^emulator-\d+" | ForEach-Object {
        $serial = $_.Matches[0].Value
        & $adb -s $serial emu kill | Out-Null
        Write-Host "Stopped $serial"
    }
    return
}

if (-not (Test-Path $emulator)) { throw "Emulator not found. Run scripts\setup.ps1 first." }
# adb auto-detects emulators on console ports 5554-5682, i.e. 64 per machine
if ($Count -gt 64) { throw "One machine can host at most 64 auto-detected emulators." }

# Each instance commits roughly its RAM plus ~2.5 GB of emulator overhead. When Windows runs out
# of commit (RAM + page file) a new emulator freezes during start-up instead of failing cleanly.
$perPhoneGB = $MemoryMB / 1024 + 2.5
$freeCommitGB = (Get-CimInstance Win32_OperatingSystem).FreeVirtualMemory / 1MB
$fits = [math]::Floor(($freeCommitGB - 2) / $perPhoneGB)   # keep 2 GB for Windows itself
if ($fits -lt $Count) {
    Write-Warning ("Only about {0} more phone(s) fit in memory ({1:N1} GB free commit, ~{2:N1} GB each). " +
                   "Starting {0}. For more: lower -MemoryMB, close apps, or enlarge the Windows page file." -f
                   [math]::Max($fits, 0), $freeCommitGB, $perPhoneGB)
    $Count = [math]::Max($fits, 0)
}

$running = (& $adb devices) -match "^emulator-(\d+)" | ForEach-Object { [int]($_ -replace "^emulator-(\d+).*", '$1') }
$started = 0
for ($port = 5554; $port -le 5682 -and $started -lt $Count; $port += 2) {
    if ($running -contains $port) { continue }
    $emuArgs = @("-avd", $AvdName, "-port", $port, "-read-only", "-no-snapshot", "-no-audio",
                 "-no-boot-anim", "-memory", $MemoryMB, "-cores", $Cores, "-gpu", $Gpu)
    if (-not $ShowWindows) { $emuArgs += "-no-window" }
    Start-Process -FilePath $emulator -ArgumentList $emuArgs -WindowStyle Hidden
    Write-Host "Starting emulator-$port"
    $started++
    Start-Sleep -Milliseconds 1500   # stagger boots so the CPU is not swamped at once
}
Write-Host "$started phone(s) starting. They appear in the grid once booted (about 30-90 s)."
