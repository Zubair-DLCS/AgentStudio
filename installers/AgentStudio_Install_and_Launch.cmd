@echo off
setlocal DisableDelayedExpansion
title AgentStudio Academic Pro - Install and Launch
set "AGENTSTUDIO_INSTALLER=%~f0"
powershell.exe -NoLogo -NoProfile -Command "$ErrorActionPreference='Stop'; $lines=Get-Content -LiteralPath $env:AGENTSTUDIO_INSTALLER; $m=[Array]::IndexOf($lines,'# POWERSHELL_PAYLOAD'); if($m -lt 0){throw 'Launcher payload is missing'}; & ([scriptblock]::Create(($lines[($m+1)..($lines.Length-1)] -join [Environment]::NewLine)))"
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" (
  echo.
  echo Installation or launch did not complete. See the message above.
  echo Run this same file again after resolving the problem.
  if not "%AGENTSTUDIO_CI_TEST%"=="1" pause
)
exit /b %RESULT%
# POWERSHELL_PAYLOAD
# AgentStudio single-user Windows x64 launcher. Source pinned to the verified PR #18 merge.
# No paid services, global PATH changes, GPU, or credentials required.
$ErrorActionPreference = 'Stop'
$ciTest = ($env:GITHUB_ACTIONS -eq 'true' -and $env:AGENTSTUDIO_CI_TEST -eq '1')
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$commit = '4de8957056c4a943912b80a88d46bc336d3245fe'
$revision = '5c38ec7c405ec4b44b94cc5a9bb96e735b38267a'
$root = Join-Path $env:LOCALAPPDATA 'AgentStudio-AcademicPro'
$src = Join-Path $root ('source-' + $commit.Substring(0,12))
$prefix = Join-Path $root 'python312'
$cache = Join-Path $root 'downloads'
$hf = Join-Path $root 'hf-cache'
$baseReady = Join-Path $root ('base-ready-' + $commit.Substring(0,12))
$semanticReady = Join-Path $root ('semantic-ready-' + $revision.Substring(0,12))
$ocrReady = Join-Path $root 'ocr-ready'
$lock = $null
$server = $null
function Step([string]$message) { Write-Host "`n== $message ==" -ForegroundColor Cyan }
function Native([string]$exe, [string[]]$arguments) {
    & $exe @arguments
    if ($LASTEXITCODE -ne 0) { throw ("Command failed (exit " + $LASTEXITCODE + "): " + $exe) }
}
function Download([string]$url,[string]$dest) {
    $tmp = $dest + '.partial'
    if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Force }
    Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $tmp -TimeoutSec 600
    Move-Item -LiteralPath $tmp -Destination $dest -Force
}
function Verify-Hash([string]$file,[string]$expected) {
    if ($expected -notmatch '^[a-fA-F0-9]{64}$') { throw 'Invalid download checksum' }
    $actual = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash
    if ($actual -ne $expected) { throw ("Download checksum mismatch: " + $file) }
}
function Find-Conda {
    $candidates = @()
    if ($env:CONDA_EXE) { $candidates += $env:CONDA_EXE }
    $command = Get-Command conda.exe -ErrorAction SilentlyContinue
    if ($command) { $candidates += $command.Source }
    $bases = @(
        (Join-Path $env:USERPROFILE 'anaconda3'),
        (Join-Path $env:USERPROFILE 'miniconda3'),
        (Join-Path $env:USERPROFILE 'miniforge3'),
        (Join-Path $env:LOCALAPPDATA 'anaconda3'),
        (Join-Path $env:LOCALAPPDATA 'miniconda3'),
        (Join-Path $env:LOCALAPPDATA 'miniforge3'),
        (Join-Path $env:ProgramData 'anaconda3'),
        (Join-Path $env:ProgramData 'miniconda3'),
        (Join-Path $root 'miniforge')
    )
    foreach ($b in $bases) { $candidates += (Join-Path $b 'Scripts\conda.exe') }
    foreach ($c in $candidates) {
        if ($c -and (Test-Path -LiteralPath $c -PathType Leaf)) { return $c }
    }
    return $null
}
function CondaRun([string[]]$arguments) {
    Native $script:conda (@('run','--no-capture-output','--prefix',$prefix) + $arguments)
}
try {
    if (-not [Environment]::Is64BitOperatingSystem -or
        ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64' -and $env:PROCESSOR_ARCHITEW6432 -ne 'AMD64')) {
        throw 'This launcher targets a 64-bit Intel/AMD Windows laptop.'
    }
    New-Item -ItemType Directory -Force -Path $root,$cache,$hf | Out-Null
    $lock = [IO.File]::Open((Join-Path $root 'launcher.lock'), 'OpenOrCreate','ReadWrite','None')
    Write-Host 'AgentStudio Academic Pro - private, local, CPU-only setup' -ForegroundColor Green
    Write-Host "Install location: $root"
    Write-Host 'First run downloads dependencies. Internet and several GB of free disk space are needed.'
    Write-Host 'Subsequent runs reuse the installed files. No subscription or API key is required.'
    # Keep all app configuration private to this process.
    $env:AGENTSTUDIO_PROVIDER = 'demo'
    $env:HF_HOME = $hf
    $env:HF_HUB_DISABLE_TELEMETRY = '1'
    $env:HF_HUB_DISABLE_XET = '1'
    $env:OMP_NUM_THREADS = '2'

    Step 'Get the validated AgentStudio source'
    if (-not (Test-Path -LiteralPath (Join-Path $src 'backend\academic_space.py'))) {
        if (Test-Path -LiteralPath $src) { throw "The source folder is incomplete. Rename it and run again: $src" }
        $zip = Join-Path $cache ('agentstudio-' + $commit + '.zip')
        Download ("https://github.com/Zubair-DLCS/AgentStudio/archive/" + $commit + ".zip") $zip
        $stage = Join-Path $root ('extract-' + [Guid]::NewGuid().ToString('N'))
        try {
            Expand-Archive -LiteralPath $zip -DestinationPath $stage
            $top = @(Get-ChildItem -LiteralPath $stage -Directory)
            if ($top.Count -ne 1) { throw 'Unexpected GitHub archive layout' }
            foreach ($required in @('backend\academic_space.py','requirements.txt','requirements-academic-semantic.txt','frontend\package.json')) {
                if (-not (Test-Path -LiteralPath (Join-Path $top[0].FullName $required))) {
                    throw "Missing required source file: $required"
                }
            }
            Move-Item -LiteralPath $top[0].FullName -Destination $src
            Remove-Item -LiteralPath $zip -Force
        } finally { if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force } }
    }

    Step 'Find or install Conda'
    $script:conda = Find-Conda
    if (-not $script:conda) {
        Write-Host 'Existing Conda not found. Installing official Miniforge for this user only.'
        $miniforge = Join-Path $root 'miniforge'
        if (Test-Path -LiteralPath $miniforge) { throw "Incomplete Miniforge installation: $miniforge" }
        $release = Invoke-RestMethod -Uri 'https://api.github.com/repos/conda-forge/miniforge/releases/latest' -Headers @{'User-Agent'='AgentStudio-Local-Installer'} -TimeoutSec 60
        $asset = @($release.assets | Where-Object {$_.name -eq 'Miniforge3-Windows-x86_64.exe'})
        if ($asset.Count -ne 1) { throw 'Official Windows Miniforge installer not found' }
        $exe = Join-Path $cache 'Miniforge3-Windows-x86_64.exe'
        $expected = $null
        if ($asset[0].digest -match '^sha256:([a-fA-F0-9]{64})$') { $expected=$Matches[1] }
        if (-not $expected) {
            $checksum = @($release.assets | Where-Object {$_.name -eq 'Miniforge3-Windows-x86_64.exe.sha256'})
            if ($checksum.Count -ne 1) { throw 'Official Miniforge SHA-256 unavailable; installation stopped safely' }
            $sumfile = Join-Path $cache 'Miniforge.sha256'
            Download $checksum[0].browser_download_url $sumfile
            $checksumText = Get-Content -LiteralPath $sumfile -Raw
            if ($checksumText -match '\b([a-fA-F0-9]{64})\b') { $expected=$Matches[1] }
        }
        Download $asset[0].browser_download_url $exe
        Verify-Hash $exe $expected
        $p = Start-Process -FilePath $exe -ArgumentList ("/InstallationType=JustMe /RegisterPython=0 /AddToPath=0 /S /D=" + $miniforge) -Wait -PassThru
        if ($p.ExitCode -ne 0) { throw "Miniforge setup failed ($($p.ExitCode))" }
        Remove-Item -LiteralPath $exe -Force
        $script:conda = Find-Conda
        if (-not $script:conda) { throw 'Conda could not be located after installation' }
    }

    Step 'Python 3.12 and application dependencies'
    if (-not (Test-Path -LiteralPath (Join-Path $prefix 'python.exe'))) {
        Native $script:conda @('create','--yes','--prefix',$prefix,'--override-channels','--channel','conda-forge','python=3.12','pip')
    }
    Set-Location -LiteralPath $src
    if (-not (Test-Path -LiteralPath $baseReady) -or -not (Test-Path -LiteralPath (Join-Path $src 'static\index.html'))) {
        CondaRun @('python','-m','pip','install','-r','requirements.txt')
        CondaRun @('python','-m','pip','check')
        CondaRun @('python','-c','import backend.academic_space')
        Step 'Get portable Node.js 22 and build the website'
        $nodeHome = Join-Path $root 'node22'
        if (-not (Test-Path -LiteralPath (Join-Path $nodeHome 'npm.cmd'))) {
            if (Test-Path -LiteralPath $nodeHome) { throw "Incomplete Node installation: $nodeHome" }
            $manifestFile = Join-Path $cache 'node22-SHASUMS256.txt'
            Download 'https://nodejs.org/dist/latest-v22.x/SHASUMS256.txt' $manifestFile
            $line = @(Get-Content -LiteralPath $manifestFile | Where-Object {$_ -match '^[0-9a-fA-F]{64}\s+node-v22\.\d+\.\d+-win-x64\.zip$'})
            if ($line.Count -ne 1 -or $line[0] -notmatch '^([0-9a-fA-F]{64})\s+(node-(v22\.\d+\.\d+)-win-x64\.zip)$') {
                throw 'Official Node.js Windows x64 checksum not found'
            }
            $expected=$Matches[1]; $name=$Matches[2]; $version=$Matches[3]
            $nodeZip=Join-Path $cache $name
            Download ("https://nodejs.org/dist/$version/$name") $nodeZip
            Verify-Hash $nodeZip $expected
            $nodeStage=Join-Path $root ('node-extract-' + [Guid]::NewGuid().ToString('N'))
            try {
                Expand-Archive -LiteralPath $nodeZip -DestinationPath $nodeStage
                $nodeDir=Join-Path $nodeStage ($name -replace '\.zip$','')
                if (-not (Test-Path -LiteralPath (Join-Path $nodeDir 'npm.cmd'))) { throw 'Unexpected Node.js archive' }
                Move-Item -LiteralPath $nodeDir -Destination $nodeHome
                Remove-Item -LiteralPath $nodeZip -Force
            } finally { if (Test-Path -LiteralPath $nodeStage) { Remove-Item -LiteralPath $nodeStage -Recurse -Force } }
        }
        $env:PATH = "$nodeHome;$env:PATH"
        $env:VITE_ACADEMIC_ONLY = 'true'
        Push-Location (Join-Path $src 'frontend')
        try {
            $npm = Join-Path $nodeHome 'npm.cmd'
            if (Test-Path 'package-lock.json') { Native $npm @('ci','--no-audit','--no-fund') }
            else { Native $npm @('install','--no-audit','--no-fund') }
            Native $npm @('run','build')
        } finally { Pop-Location }
        $static = Join-Path $src 'static'
        New-Item -ItemType Directory -Force -Path $static | Out-Null
        Copy-Item -Path (Join-Path $src 'frontend\dist\*') -Destination $static -Recurse -Force
        if (-not (Test-Path -LiteralPath (Join-Path $static 'index.html'))) { throw 'Website build is missing index.html' }
        Set-Content -LiteralPath $baseReady -Value $commit -Encoding ASCII
    } else { Write-Host 'Existing Python dependencies and website build reused.' }

    Step 'Optional local OCR support'
    if (-not (Test-Path -LiteralPath $ocrReady)) {
        try {
            Native $script:conda @('install','--yes','--prefix',$prefix,'--override-channels','--channel','conda-forge','--freeze-installed','poppler','tesseract')
            CondaRun @('python','-c',"import shutil; assert shutil.which('pdftoppm') and shutil.which('tesseract')")
            Set-Content -LiteralPath $ocrReady -Value 'installed' -Encoding ASCII
        } catch {
            Write-Warning ('OCR could not be configured; text-based PDF analysis still works. ' + $_.Exception.Message)
        }
    }

    Step 'Optional Hugging Face CPU semantic model'
    $env:AGENTSTUDIO_HF_REVISION = $revision
    if (-not (Test-Path -LiteralPath $semanticReady)) {
        try {
            Remove-Item Env:HF_HUB_OFFLINE -ErrorAction SilentlyContinue
            CondaRun @('python','-m','pip','install','torch','--index-url','https://download.pytorch.org/whl/cpu')
            CondaRun @('python','-m','pip','install','-r','requirements-academic-semantic.txt')
            $modelSetup = Join-Path $root 'prepare-model.py'
            @'
import os
from huggingface_hub import snapshot_download
snapshot_download("BAAI/bge-small-en-v1.5", revision=os.environ["AGENTSTUDIO_HF_REVISION"],
                  allow_patterns=["*.json", "*.txt", "*.safetensors"])
from backend.academic_discovery import local_embeddings
vectors = local_embeddings("scientific evidence", ["A controlled experiment reports a finding."])
assert len(vectors) == 2 and len(vectors[0]) > 0
print("Local CPU semantic model verified.")
'@ | Set-Content -LiteralPath $modelSetup -Encoding ASCII
            # Import the repository from the one-time model setup script.
            $env:PYTHONPATH = $src
            CondaRun @('python',$modelSetup)
            Remove-Item -LiteralPath $modelSetup -Force
            Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
            Set-Content -LiteralPath $semanticReady -Value $revision -Encoding ASCII
        } catch {
            Remove-Item Env:AGENTSTUDIO_HF_REVISION -ErrorAction SilentlyContinue
            Write-Warning ('Semantic model unavailable; lexical discovery still works. The next launch can retry. ' + $_.Exception.Message)
        }
    } else { Write-Host 'Cached local semantic model reused.' }
    $env:HF_HUB_OFFLINE = '1'

    Step 'Start the private localhost application'
    # Use a new random session password, not a shared or default password.
    $bytes = New-Object byte[] 24
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    $env:ACADEMIC_PREVIEW_PASSWORD = [BitConverter]::ToString($bytes).Replace('-','').ToLowerInvariant()
    # Avoid shutting down an unrelated server or binding to a shared interface.
    $port = 8000
    while ($port -le 8010) {
        $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,$port)
        try { $listener.Start(); $listener.Stop(); break } catch { $port++ }
    }
    if ($port -gt 8010) { throw 'No available localhost port between 8000 and 8010.' }
    $url = "http://127.0.0.1:$port"
    # Build the Authorization header for this local readiness probe only.
    $encoded = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes('researcher:'+$env:ACADEMIC_PREVIEW_PASSWORD))
    $headers = @{Authorization=('Basic '+$encoded)}
    $env:PATH = "$prefix;$prefix\Scripts;$prefix\Library\bin;$prefix\Library\mingw-w64\bin;$env:PATH"
    $env:CONDA_PREFIX = $prefix
    $python = Join-Path $prefix 'python.exe'
    $server = Start-Process -FilePath $python -ArgumentList @('-m','uvicorn','backend.academic_space:app','--host','127.0.0.1','--port',"$port",'--workers','1','--no-access-log') -WorkingDirectory $src -NoNewWindow -PassThru
    $ready = $false
    for ($i=0; $i -lt 90; $i++) {
        if ($server.HasExited) { throw "AgentStudio server exited before startup (exit $($server.ExitCode))." }
        try {
            $r = Invoke-RestMethod -Uri ($url+'/api/health') -Headers $headers -TimeoutSec 2
            if ($r.status -eq 'ok' -and $r.scope -eq 'private_single_user_preview') { $ready=$true; break }
        } catch {}
        Start-Sleep -Seconds 1
    }
    if (-not $ready) { throw 'AgentStudio did not become ready within the startup timeout.' }
    Write-Host "`nAcademic Pro is running at $url" -ForegroundColor Green
    if ($ciTest) {
        if (-not $env:AGENTSTUDIO_CI_PYTHON -or -not $env:AGENTSTUDIO_CI_SCRIPT) { throw 'CI smoke-test configuration missing' }
        $env:AGENTSTUDIO_CI_URL = $url
        $env:AGENTSTUDIO_CI_OCR_READY = [string](Test-Path -LiteralPath $ocrReady)
        $env:AGENTSTUDIO_CI_SEMANTIC_READY = [string](Test-Path -LiteralPath $semanticReady)
        $env:AGENTSTUDIO_CI_INSTALL_ROOT = $root
        Native $env:AGENTSTUDIO_CI_PYTHON @($env:AGENTSTUDIO_CI_SCRIPT)
        Write-Host 'WINDOWS_LAUNCHER_CI_PASS' -ForegroundColor Green
        return
    }
    Write-Host 'Browser login (valid only for this session):'
    Write-Host 'Username: researcher'
    Write-Host ('Password: ' + $env:ACADEMIC_PREVIEW_PASSWORD)
    Write-Host 'Keep this window open. Press Ctrl+C to stop AgentStudio.'
    Start-Process $url
    Wait-Process -Id $server.Id
} catch {
    Write-Host ("`nERROR: " + $_.Exception.Message) -ForegroundColor Red
    Write-Host "Installation files are in $root. Run this launcher again to retry."
    exit 1
} finally {
    if ($server -and -not $server.HasExited) {
        Stop-Process -Id $server.Id -ErrorAction SilentlyContinue
    }
    Remove-Item Env:ACADEMIC_PREVIEW_PASSWORD -ErrorAction SilentlyContinue
    if ($lock) { $lock.Dispose() }
}
