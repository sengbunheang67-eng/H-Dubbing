# H Dubbing - prepares the bundled Python and installs the AI libraries (run by Setup, or "Repair").
# Usage: powershell -ExecutionPolicy Bypass -File setup_env.ps1 -AppDir "C:\...\H Dubbing"
param(
    [Parameter(Mandatory = $true)][string]$AppDir
)

# "Continue": pip/python write warnings to stderr, which PowerShell 5.1 would turn into fatal errors
# under "Stop". Every native step is checked with $LASTEXITCODE instead.
$ErrorActionPreference = "Continue"
$Host.UI.RawUI.WindowTitle = "H Dubbing - Installing AI libraries (please keep this window open)"
$py = Join-Path $AppDir "python\python.exe"
$logDir = Join-Path $AppDir "workspace\logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir "install.log"
Start-Transcript -Path $log -Append | Out-Null

function Step($text) { Write-Host ""; Write-Host "==> $text" -ForegroundColor Cyan }
function Fail($text) {
    Write-Host ""
    Write-Host "ERROR: $text" -ForegroundColor Red
    Write-Host "Log: $log"
    Stop-Transcript | Out-Null
    exit 1
}

Write-Host "=====================================================" -ForegroundColor Red
Write-Host "   H DUBBING - KHMER AI STUDIO  |  by Seng Bunheang" -ForegroundColor Red
Write-Host "=====================================================" -ForegroundColor Red
Write-Host "Downloading and installing the AI libraries (about 3-5 GB)."
Write-Host "This takes 10-30 minutes depending on your internet. Do not close this window."

if (-not (Test-Path $py)) { Fail "Bundled Python not found: $py" }

# 1. Embedded Python: enable site-packages and let it import the app's own packages (core, ui ...)
Step "Preparing Python"
$pth = Get-ChildItem (Join-Path $AppDir "python") -Filter "python*._pth" | Select-Object -First 1
if ($pth) {
    $zip = (Get-ChildItem (Join-Path $AppDir "python") -Filter "python3*.zip" | Select-Object -First 1).Name
    $content = @($zip, ".", "..", "Lib\site-packages", "import site")
    Set-Content -Path $pth.FullName -Value $content -Encoding ASCII
}

# 2. pip
Step "Installing pip"
& $py -m pip --version *> $null
if ($LASTEXITCODE -ne 0) {
    & $py (Join-Path $AppDir "installer\get-pip.py") --no-warn-script-location
    if ($LASTEXITCODE -ne 0) { Fail "Could not install pip (check the internet connection)." }
}
& $py -m pip install --upgrade --no-warn-script-location "pip<27" "setuptools<81" wheel
if ($LASTEXITCODE -ne 0) { Fail "Could not update pip (check the internet connection)." }

# 3. torch: CUDA build when an NVIDIA GPU is present, CPU build otherwise
$hasNvidia = (Test-Path "$env:SystemRoot\System32\nvidia-smi.exe") -or [bool](Get-Command nvidia-smi -ErrorAction SilentlyContinue)
if ($hasNvidia) {
    Step "Installing PyTorch for NVIDIA GPU (CUDA 12.1) - about 2.5 GB"
    $torchIndex = "https://download.pytorch.org/whl/cu121"
} else {
    Step "Installing PyTorch (CPU, no NVIDIA GPU found) - about 200 MB"
    $torchIndex = "https://download.pytorch.org/whl/cpu"
}
& $py -m pip install --no-warn-script-location "torch==2.5.1" "torchaudio==2.5.1" --index-url $torchIndex
if ($LASTEXITCODE -ne 0) { Fail "Could not install PyTorch (check the internet connection, then run 'Repair H Dubbing')." }

# 4. everything else, pinned
Step "Installing the other libraries"
& $py -m pip install --no-warn-script-location -r (Join-Path $AppDir "installer\requirements-lock.txt")
if ($LASTEXITCODE -ne 0) { Fail "Could not install the libraries (check the internet connection, then run 'Repair H Dubbing')." }

# 5. check
Step "Checking the installation"
Push-Location $AppDir
& $py -c "import PyQt6.QtWidgets, torch, whisper, demucs, funasr, sklearn, cv2, edge_tts, soundfile; import core.batch_manager, ui.main_window; print('torch', torch.__version__, '| CUDA:', torch.cuda.is_available())"
$ok = $LASTEXITCODE
Pop-Location
if ($ok -ne 0) { Fail "Libraries were installed but the app could not load them." }

Write-Host ""
Write-Host "H Dubbing is ready!" -ForegroundColor Green
Stop-Transcript | Out-Null
exit 0
