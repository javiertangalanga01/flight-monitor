$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host ""
Write-Host "=============================================="
Write-Host " Flight Monitor - Windows setup"
Write-Host "=============================================="
Write-Host ""

# Prefer the Python launcher, but accept a regular python command.
$Launcher = Get-Command py -ErrorAction SilentlyContinue
if ($Launcher) {
    $PythonCommand = "py"
    $PythonArgs = @("-3")
} else {
    $Launcher = Get-Command python -ErrorAction SilentlyContinue
    if (-not $Launcher) {
        throw "Python 3.10 or newer is required. Install Python from https://www.python.org/downloads/windows/ and run this script again."
    }
    $PythonCommand = "python"
    $PythonArgs = @()
}

$Version = & $PythonCommand @PythonArgs -c "import sys; print('%d.%d' % sys.version_info[:2])"
if ($LASTEXITCODE -ne 0) {
    throw "Could not start Python. Install Python 3.10 or newer."
}
$Parts = $Version.Split(".")
if ([int]$Parts[0] -lt 3 -or ([int]$Parts[0] -eq 3 -and [int]$Parts[1] -lt 10)) {
    throw "Python 3.10 or newer is required. Detected Python $Version."
}

$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating an isolated Python environment..."
    & $PythonCommand @PythonArgs -m venv ".venv"
    if ($LASTEXITCODE -ne 0) { throw "Could not create the Python environment." }
}

Write-Host "Installing free Python packages..."
& $VenvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "Could not update pip." }

& $VenvPython -m pip install -r "requirements.txt"
if ($LASTEXITCODE -ne 0) { throw "Could not install project requirements." }

Write-Host "Installing the Chromium browser used by Playwright..."
& $VenvPython -m playwright install chromium
if ($LASTEXITCODE -ne 0) { throw "Could not install Chromium." }

$ConfigPath = Join-Path $Root "config.json"
if (-not (Test-Path $ConfigPath)) {
    Copy-Item (Join-Path $Root "config.example.json") $ConfigPath
    Write-Host "Created config.json from config.example.json."
} else {
    Write-Host "Existing config.json preserved."
}

Write-Host ""
Write-Host "Setup finished. No paid API, credit card, or cloud service was configured."
Write-Host "Next: add your Telegram token and chat ID privately in config.json"
Write-Host "Then run .\run_windows.bat to start a manual check."
Write-Host ""
