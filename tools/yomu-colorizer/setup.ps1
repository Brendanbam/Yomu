# Installs the Yomu colorizer on this PC and starts it, now and at every login.
# Run it again to update; it keeps what's already downloaded.
#
#   irm https://raw.githubusercontent.com/Brendanbam/Yomu/main/tools/yomu-colorizer/setup.ps1 | iex

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$Port = 8746
$InstallDir = Join-Path $env:LOCALAPPDATA 'YomuColorizer'
$RawBase = 'https://raw.githubusercontent.com/Brendanbam/Yomu/main/tools/yomu-colorizer'
$ModelRepo = 'https://github.com/qweasdd/manga-colorization-v2'
$CobraRepo = 'https://github.com/zhuang2002/Cobra'
$GeneratorDriveId = '1qmxUEKADkEM4iYLp1fpPLLKnfZ6tcF-t'
$DenoiserDriveId = '161oyQcYpdkVdw8gKz_MA8RD-Wtg9XDp3'

function Step($text) { Write-Host "`n==> $text" -ForegroundColor Cyan }

function Run($exe, [string[]]$arguments) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw "$exe $($arguments -join ' ') failed (exit $LASTEXITCODE)" }
}

function Find-Python {
    foreach ($version in '3.12', '3.11') {
        try {
            $path = & py "-$version" -c 'import sys; print(sys.executable)' 2>$null
            if ($LASTEXITCODE -eq 0 -and $path) { return $path.Trim() }
        } catch { }
    }
    return $null
}

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
Set-Location $InstallDir

Step 'Checking Python and Git'
$python = Find-Python
if (-not $python) {
    Run winget @('install', '-e', '--id', 'Python.Python.3.12', '--accept-package-agreements', '--accept-source-agreements')
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
    $python = Find-Python
    if (-not $python) { throw 'Python 3.12 was installed but could not be found. Open a new PowerShell window and run this again.' }
}
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Run winget @('install', '-e', '--id', 'Git.Git', '--accept-package-agreements', '--accept-source-agreements')
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}
Write-Host "Python: $python"

Step 'Downloading the colorizer'
foreach ($file in 'server.py', 'anime_references.py', 'cobra_colorizer.py') {
    Invoke-WebRequest "$RawBase/$file" -OutFile (Join-Path $InstallDir $file)
}
if (-not (Test-Path 'manga-colorization-v2')) {
    Run git @('clone', '--depth', '1', $ModelRepo, 'manga-colorization-v2')
}
if (-not (Test-Path 'Cobra')) {
    Run git @('clone', '--depth', '1', $CobraRepo, 'Cobra')
}

Step 'Setting up Python packages (the first time downloads about 3 GB)'
if (-not (Test-Path 'venv')) { Run $python @('-m', 'venv', 'venv') }
$venvPython = Join-Path $InstallDir 'venv\Scripts\python.exe'
Run $venvPython @('-m', 'pip', 'install', '--upgrade', 'pip', '--quiet')
# CUDA 12.8 builds are the first to support RTX 50-series cards
$torchIndex = if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) { 'https://download.pytorch.org/whl/cu128' } else { 'https://download.pytorch.org/whl/cpu' }
Run $venvPython @('-m', 'pip', 'install', 'torch', 'torchvision', '--index-url', $torchIndex, '--quiet')
Run $venvPython @('-m', 'pip', 'install', 'opencv-python', 'numpy', 'gdown', 'pillow', 'matplotlib', '--quiet')
# Cobra's own fork of diffusers, and the versions it was built against
Run $venvPython @('-m', 'pip', 'install', '-e', (Join-Path $InstallDir 'Cobra\diffusers'), '--quiet')
Run $venvPython @('-m', 'pip', 'install', 'transformers==4.48.3', 'huggingface-hub==0.30.2', 'accelerate==1.5.2', 'peft==0.15.0',
    'safetensors==0.5.3', 'sentencepiece==0.2.0', 'einops==0.8.1', '--quiet')

Step 'Downloading the model weights'
$generator = 'manga-colorization-v2\networks\generator.zip'
if (-not (Test-Path $generator)) {
    Run $venvPython @('-m', 'gdown', $GeneratorDriveId, '-O', $generator)
}
$denoiser = 'manga-colorization-v2\denoising\models\net_rgb.pth'
if (-not (Test-Path $denoiser)) {
    New-Item -ItemType Directory -Force -Path (Split-Path $denoiser) | Out-Null
    $download = Join-Path $InstallDir 'denoiser.download'
    Run $venvPython @('-m', 'gdown', $DenoiserDriveId, '-O', $download)
    # The download is either the weights themselves or a zip holding them
    $unpack = @"
import shutil, sys, zipfile
src, dst = sys.argv[1], sys.argv[2]
if zipfile.is_zipfile(src):
    with zipfile.ZipFile(src) as z:
        names = [n for n in z.namelist() if n.endswith('net_rgb.pth')]
        if names:
            with z.open(names[0]) as f, open(dst, 'wb') as out:
                shutil.copyfileobj(f, out)
            sys.exit(0)
shutil.copyfile(src, dst)
"@
    Run $venvPython @('-c', $unpack, $download, $denoiser)
    Remove-Item $download
}

if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    Step 'Downloading the anime-reference model (about 8 GB the first time)'
    $env:HF_HOME = Join-Path $InstallDir 'hf'
    Push-Location (Join-Path $InstallDir 'Cobra')
    try {
        Run $venvPython @('-c', 'import sys; sys.path.insert(0, r"' + $InstallDir + '"); import cobra_colorizer; cobra_colorizer.download_weights()')
    } finally {
        Pop-Location
    }
}

Step 'Allowing your phone to reach it on your home network'
$rule = Get-NetFirewallRule -DisplayName 'Yomu colorizer' -ErrorAction SilentlyContinue
if (-not $rule) {
    $command = "New-NetFirewallRule -DisplayName 'Yomu colorizer' -Direction Inbound -Protocol TCP -LocalPort $Port -Action Allow -Profile Private"
    Start-Process powershell -Verb RunAs -Wait -ArgumentList '-NoProfile', '-Command', $command
}

Step 'Starting it now and at every login'
$pythonw = Join-Path $InstallDir 'venv\Scripts\pythonw.exe'
$startup = [Environment]::GetFolderPath('Startup')
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut((Join-Path $startup 'Yomu colorizer.lnk'))
$shortcut.TargetPath = $pythonw
$shortcut.Arguments = "`"$(Join-Path $InstallDir 'server.py')`" --port $Port"
$shortcut.WorkingDirectory = $InstallDir
$shortcut.Save()

Get-CimInstance Win32_Process -Filter "Name = 'pythonw.exe'" |
    Where-Object { $_.CommandLine -like "*YomuColorizer*server.py*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Process $pythonw -ArgumentList "`"$(Join-Path $InstallDir 'server.py')`"", '--port', $Port -WorkingDirectory $InstallDir

# Loading both models takes a minute or two
$health = $null
foreach ($i in 1..150) {
    Start-Sleep -Seconds 2
    try { $health = Invoke-RestMethod "http://127.0.0.1:$Port/health"; break } catch { }
}
if (-not $health) { throw "The colorizer didn't start. See $(Join-Path $InstallDir 'colorizer.log')" }

Step 'Testing it on a sample page'
$sample = Join-Path $InstallDir 'manga-colorization-v2\figures\bw1.jpg'
$result = Join-Path $InstallDir 'sample-colorized.jpg'
$timer = [Diagnostics.Stopwatch]::StartNew()
Invoke-WebRequest "http://127.0.0.1:$Port/colorize" -Method Post -InFile $sample -ContentType 'application/octet-stream' -OutFile $result
Write-Host ("Colored a page in {0:N1} s on {1}" -f $timer.Elapsed.TotalSeconds, $health.device)
if (-not $health.anime) {
    Write-Host "Anime-reference coloring couldn't start, so every series uses the basic colorizer. See $(Join-Path $InstallDir 'colorizer.log')" -ForegroundColor Yellow
}
Remove-Item $result

$addresses = Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object { $_.PrefixOrigin -in 'Dhcp', 'Manual' -and $_.IPAddress -notlike '169.254.*' -and $_.IPAddress -ne '127.0.0.1' } |
    Select-Object -ExpandProperty IPAddress
Write-Host "`nDone. In Yomu, go to Settings > Reader > Colorize and set the server address to:" -ForegroundColor Green
foreach ($address in $addresses) { Write-Host "    http://${address}:$Port" -ForegroundColor Green }
