# Curator one-click setup for Windows 10/11.
#
#   Double-click install.bat   (or: powershell -ExecutionPolicy Bypass -File install.ps1)
#
# What it does - safe to run again at any time:
#   1. Finds Python 3.10+ (installs Python 3.12 with winget when it is missing)
#   2. Creates a private environment in .venv and installs Curator's packages
#   3. Creates curator\config.json from the example when there is none
#   4. Makes Curator shortcuts (desktop, Start Menu, this folder)
#   5. Starts Curator - its first-run wizard asks for your Spotify Client ID
#
# Options:  -NoLaunch   do not start Curator at the end
#           -NoShortcut do not create shortcuts (the installer makes its own)
#           -InInstaller called by the Curator installer (error popup + log)

param(
    [switch]$NoLaunch,
    [switch]$NoShortcut,
    [switch]$InInstaller
)

$ErrorActionPreference = "Stop"
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$CuratorDir = Join-Path $Root "curator"
$Venv = Join-Path $Root ".venv"
$VenvPython = Join-Path $Venv "Scripts\python.exe"
$VenvPythonw = Join-Path $Venv "Scripts\pythonw.exe"
$Log = Join-Path $Root "install.log"

function Say([string]$Message) {
    Write-Host $Message
    try {
        Add-Content -Path $Log -Value ("[" + (Get-Date -Format "HH:mm:ss") + "] " + $Message) -Encoding UTF8
    } catch { }
}

function Fail([string]$Message) {
    Say ""
    Say "SETUP FAILED: $Message"
    if ($InInstaller) {
        try {
            $shell = New-Object -ComObject WScript.Shell
            $shell.Popup(
                "Curator could not finish preparing.`n`n" + $Message + "`n`nThe details are in install.log next to Curator. Run Curator again to retry.",
                0, "Curator setup", 16) | Out-Null
        } catch { }
    }
    exit 1
}

$ProbeCode = "import sys; print(sys.executable); print(1 if sys.version_info >= (3,10) else 0)"

function Invoke-PythonProbe([string]$Exe, [string[]]$ExtraArgs = @()) {
    try {
        $out = @(& $Exe @ExtraArgs -c $ProbeCode 2>$null)
        if ($LASTEXITCODE -eq 0 -and $out.Count -ge 2 -and $out[-1].ToString().Trim() -eq "1") {
            return $out[0].ToString().Trim()
        }
    } catch { }
    return $null
}

function Find-Python {
    # 1) the py launcher (py -3), 2) python on PATH, 3) the usual install folders
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $found = Invoke-PythonProbe -Exe "py" -ExtraArgs @("-3")
        if ($found) { return $found }
    }
    $candidates = @()
    foreach ($name in @("python", "python3")) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($cmd -and $cmd.Source) { $candidates += $cmd.Source }
    }
    $patterns = @(
        "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe",
        "C:\Python3*\python.exe",
        "$env:ProgramFiles\Python3*\python.exe"
    )
    foreach ($pattern in $patterns) {
        $candidates += @(Get-ChildItem -Path $pattern -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })
    }
    foreach ($exe in $candidates) {
        $found = Invoke-PythonProbe -Exe $exe
        if ($found) { return $found }
    }
    return $null
}

Say "Curator setup"
Say ("Folder: " + $Root)

# --- 1. Python ---------------------------------------------------------------
$Python = Find-Python
if (-not $Python) {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Say "Python 3.10+ was not found - installing Python 3.12 (one time, about a minute)..."
        try {
            & winget install --id Python.Python.3.12 --exact --scope user --silent --accept-package-agreements --accept-source-agreements 2>&1 | ForEach-Object { Say ("  " + $_) }
        } catch {
            Say ("  winget: " + $_.Exception.Message)
        }
        $Python = Find-Python
    }
}
if (-not $Python) {
    Say ""
    Say "Python 3.10 or newer is needed and was not found."
    Say "1. Open https://www.python.org/downloads/windows/ and install Python 3.12"
    Say "2. Tick 'Add python.exe to PATH' in the installer"
    Say "3. Run install.bat again"
    try { Start-Process "https://www.python.org/downloads/windows/" } catch { }
    Fail "Python 3.10 or newer is needed. Install it from python.org (tick 'Add python.exe to PATH'), then run install.bat again."
}
Say ("Python: " + $Python)

# --- 2. private environment + packages ---------------------------------------
if (-not (Test-Path $VenvPython)) {
    Say "Creating the private Python environment (.venv)..."
    & $Python -m venv $Venv
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VenvPython)) {
        Fail "Could not create the Python environment in .venv. Check that Python is installed properly and try again."
    }
}

Say "Installing Curator's packages (the first time takes a few minutes)..."
& $VenvPython -m pip install --disable-pip-version-check --no-deps "faster-whisper==1.2.1"
if ($LASTEXITCODE -ne 0) {
    Fail "Could not install faster-whisper. Check your internet connection and run install.bat again."
}
& $VenvPython -m pip install --disable-pip-version-check -r (Join-Path $Root "requirements.txt")
if ($LASTEXITCODE -ne 0) {
    Fail "Could not install the packages listed in requirements.txt. Check your internet connection and run install.bat again."
}

# --- 3. config.json (defaults) ----------------------------------------------
$Config = Join-Path $CuratorDir "config.json"
if (-not (Test-Path $Config)) {
    Copy-Item (Join-Path $CuratorDir "config.example.json") $Config
    Say "Created curator\config.json (defaults - the first-run wizard asks for your Spotify Client ID)."
}

# --- 4. shortcuts ------------------------------------------------------------
if (-not $NoShortcut) {
    $lnkTarget = $VenvPythonw
    $lnkArgs = '"' + (Join-Path $CuratorDir "curator_gui.py") + '"'
    $lnkIcon = (Join-Path $CuratorDir "branding\curator.ico") + ",0"
    $places = @(
        (Join-Path $Root "Curator.lnk"),
        (Join-Path ([Environment]::GetFolderPath("Desktop")) "Curator.lnk"),
        (Join-Path ([Environment]::GetFolderPath("Programs")) "Curator.lnk")
    )
    $shell = New-Object -ComObject WScript.Shell
    $made = 0
    foreach ($lnk in $places) {
        try {
            $shortcut = $shell.CreateShortcut($lnk)
            $shortcut.TargetPath = $lnkTarget
            $shortcut.Arguments = $lnkArgs
            $shortcut.WorkingDirectory = $CuratorDir
            $shortcut.IconLocation = $lnkIcon
            $shortcut.Description = "Curator - voice control for Spotify"
            $shortcut.Save()
            $made++
        } catch {
            Say ("  could not create shortcut " + $lnk + ": " + $_.Exception.Message)
        }
    }
    Say ("Shortcuts created: " + $made + " (desktop, Start Menu, this folder).")
}

# --- 5. launch ---------------------------------------------------------------
if (-not $NoLaunch) {
    Say "Starting Curator..."
    Start-Process -FilePath $VenvPythonw -ArgumentList ('"' + (Join-Path $CuratorDir "curator_gui.py") + '"') -WorkingDirectory $CuratorDir
}

Say ""
Say "Done. Start Curator from the Curator shortcut any time."
exit 0
