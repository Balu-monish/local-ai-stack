<#
.SYNOPSIS
  Installs the local AI stack: Ollama + models, Open WebUI, SearXNG, Docling, Kokoro and the research agent.

.DESCRIPTION
  Safe to re-run: every step checks what is already there and skips it.
  Needs (installed beforehand, because they require admin rights and a reboot):
    - NVIDIA driver
    - WSL 2 and Docker Desktop (running)
    - Python 3.12 (for the research agent)

.PARAMETER InstallDir
  Where Ollama, the models and the Hugging Face cache go. Default D:\AI (falls back to C:\AI if there is no D: drive).

.PARAMETER WithAbliterated
  Also pull the uncensored secondary model (huihui_ai/qwen3.5-abliterated:9b, ~6.6 GB).

.PARAMETER SkipReportModel
  Don't pull gpt-oss:20b (~13 GB). The research agent then needs --report-model qwen3.5:9b.

.PARAMETER SkipCoding
  Skip local coding setup. New opencode installs require Node.js with npm.

.PARAMETER Rebrand
  Build and use a de-branded Open WebUI image (open-webui-custom/). Read the licence note in README.md first.

.PARAMETER WslMemoryGB
  Memory cap for WSL / Docker in GB. Default 6.
#>
[CmdletBinding()]
param(
    [string]$InstallDir = $(if (Test-Path 'D:\') { 'D:\AI' } else { 'C:\AI' }),
    [switch]$WithAbliterated,
    [switch]$SkipReportModel,
    [switch]$SkipCoding,
    [switch]$Rebrand,
    [int]$WslMemoryGB = 6
)

$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$OllamaDir = Join-Path $InstallDir 'ollama'
$ModelsDir = Join-Path $OllamaDir 'models'
$OllamaExe = Join-Path $OllamaDir 'ollama.exe'

function Write-Step($text) { Write-Host "`n=== $text" -ForegroundColor Cyan }
function Write-Ok($text)   { Write-Host "  ok    $text" -ForegroundColor Green }
function Write-Note($text) { Write-Host "  note  $text" -ForegroundColor Yellow }
function Stop-Install($text) { Write-Host "`n  STOP  $text" -ForegroundColor Red; exit 1 }

function New-Secret {
    $bytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    ($bytes | ForEach-Object { $_.ToString('x2') }) -join ''
}

function Test-Url($url) {
    try { (Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 5).StatusCode -eq 200 } catch { $false }
}

function Wait-Url($url, $seconds) {
    for ($i = 0; $i -lt $seconds; $i += 3) {
        if (Test-Url $url) { return $true }
        Start-Sleep -Seconds 3
    }
    $false
}

function Set-UserEnv($name, $value) {
    if ([Environment]::GetEnvironmentVariable($name, 'User') -ne $value) {
        [Environment]::SetEnvironmentVariable($name, $value, 'User')
        Write-Ok "$name = $value"
    }
    Set-Item -Path "Env:$name" -Value $value
}

# ---------------------------------------------------------------------------------------------
Write-Step 'Checking prerequisites'

if (-not $SkipCoding -and -not (Get-Command opencode -ErrorAction SilentlyContinue) -and
    -not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
    Stop-Install 'Install Node.js with npm for opencode, or re-run with -SkipCoding.'
}

if ([Environment]::OSVersion.Version.Build -lt 22000) { Write-Note 'Not Windows 11; this has only been used on Windows 11.' }

if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    $gpu = (& nvidia-smi --query-gpu=name,memory.total --format=csv,noheader) -join '; '
    Write-Ok "GPU: $gpu"
} else {
    Write-Note 'nvidia-smi not found: models will run on the CPU (slowly). Install the NVIDIA driver for GPU use.'
}

$ramGB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
Write-Ok "RAM: $ramGB GB"
if ($ramGB -lt 16) { Write-Note 'Under 16 GB of RAM: skip gpt-oss:20b (-SkipReportModel).' }

$neededGB = 8 + $(if (-not $SkipReportModel) { 13 } else { 0 }) + $(if ($WithAbliterated) { 7 } else { 0 }) + 12
$drive = Get-PSDrive -Name $InstallDir.Substring(0, 1)
$freeGB = [math]::Round($drive.Free / 1GB)
if ($freeGB -lt $neededGB) { Stop-Install "$InstallDir needs about $neededGB GB free (models + containers); it has $freeGB GB." }
Write-Ok "$freeGB GB free on $($drive.Name): (about $neededGB GB needed)"

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Stop-Install 'Docker is not installed. Install Docker Desktop (it also sets up WSL 2), reboot, start it, then run this again.'
}
docker info --format '{{.ServerVersion}}' *> $null
if ($LASTEXITCODE -ne 0) { Stop-Install 'Docker Desktop is not running. Start it, wait for "Engine running", then run this again.' }
Write-Ok 'Docker Desktop is running'

$python = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3.12 -c "import sys" *> $null
    if ($LASTEXITCODE -eq 0) { $python = @('py', '-3.12') }
}
if ($python) { Write-Ok 'Python 3.12 found' } else { Write-Note 'Python 3.12 not found: the research agent will be skipped. Install it and re-run.' }

# ---------------------------------------------------------------------------------------------
Write-Step 'Ollama'

Set-UserEnv 'OLLAMA_MODELS' $ModelsDir
Set-UserEnv 'OLLAMA_FLASH_ATTENTION' '1'
Set-UserEnv 'OLLAMA_KV_CACHE_TYPE' 'q8_0'
Set-UserEnv 'OLLAMA_MAX_LOADED_MODELS' '2'        # chat model + embedding model
Set-UserEnv 'OLLAMA_CONTEXT_LENGTH' '16384'
Set-UserEnv 'OLLAMA_KEEP_ALIVE' '30m'
Set-UserEnv 'OLLAMA_NO_CLOUD' '1'               # no cloud models or account features
Set-UserEnv 'HF_HOME' (Join-Path $InstallDir 'hf-cache')
New-Item -ItemType Directory -Force -Path (Join-Path $InstallDir 'chat-archive') | Out-Null
New-Item -ItemType Directory -Force -Path $ModelsDir | Out-Null

if (Test-Path $OllamaExe) {
    Write-Ok "Ollama already installed in $OllamaDir"
} else {
    $setup = Join-Path $env:TEMP 'OllamaSetup.exe'
    Write-Host '  downloading the Ollama installer...'
    Invoke-WebRequest -Uri 'https://ollama.com/download/OllamaSetup.exe' -OutFile $setup -UseBasicParsing
    Write-Host "  installing into $OllamaDir ..."
    Start-Process -FilePath $setup -ArgumentList '/VERYSILENT', '/NORESTART', '/SUPPRESSMSGBOXES', "/DIR=`"$OllamaDir`"" -Wait
    if (-not (Test-Path $OllamaExe)) { Stop-Install "Ollama did not install into $OllamaDir." }
    Write-Ok 'Ollama installed'
}

# The Ollama app keeps its own model folder in db.sqlite and passes it to the server, overriding OLLAMA_MODELS.
$appDb = Join-Path $env:LOCALAPPDATA 'Ollama\db.sqlite'
if ($python -and (Test-Path $appDb)) {
    $current = & $python[0] $python[1] -c "import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute('select models from settings').fetchone()[0])" $appDb
    $autoUpdate = & $python[0] $python[1] -c "import sqlite3,sys; print(sqlite3.connect(sys.argv[1]).execute('select auto_update_enabled from settings').fetchone()[0])" $appDb
    if ($current -ne $ModelsDir -or $autoUpdate -ne '0') {
        Write-Note "The Ollama app needs two settings changed: its own model folder (now '$current') and automatic updates (off: no hourly update checks)."
        Read-Host '  Quit Ollama now (tray icon > Quit Ollama), then press Enter' | Out-Null
        & $python[0] $python[1] -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); c.execute('update settings set models=?, auto_update_enabled=0', (sys.argv[2],)); c.commit()" $appDb $ModelsDir
        Write-Ok "Ollama app: model folder $ModelsDir, automatic updates off"
    }
}

if (-not (Test-Url 'http://127.0.0.1:11434/api/version')) {
    Write-Note 'Ollama is not running. Start "Ollama" from the Start menu (it must be started from there, not from a script).'
    if (-not (Wait-Url 'http://127.0.0.1:11434/api/version' 300)) { Stop-Install 'Ollama did not start within 5 minutes. Start it from the Start menu, then run this again.' }
}
Write-Ok 'Ollama is running'

# ---------------------------------------------------------------------------------------------
Write-Step 'WSL memory cap'

$wslConfig = Join-Path $env:USERPROFILE '.wslconfig'
$text = if (Test-Path $wslConfig) { Get-Content $wslConfig -Raw } else { '' }
if ($text -match "(?m)^\s*memory\s*=\s*${WslMemoryGB}GB\s*$") {
    Write-Ok "already ${WslMemoryGB}GB"
} else {
    if ($text -match '(?m)^\s*memory\s*=') {
        $text = $text -replace '(?m)^\s*memory\s*=.*$', "memory=${WslMemoryGB}GB"
    } elseif ($text -match '(?m)^\[wsl2\]') {
        $text = $text -replace '(?m)^\[wsl2\]\s*$', "[wsl2]`r`nmemory=${WslMemoryGB}GB"
    } else {
        $text = $text.TrimEnd() + "`r`n[wsl2]`r`nmemory=${WslMemoryGB}GB`r`n"
    }
    Set-Content -Path $wslConfig -Value $text.Trim() -Encoding ascii
    Write-Note "WSL memory cap set to ${WslMemoryGB}GB. It takes effect after 'wsl --shutdown' and restarting Docker Desktop."
}

# ---------------------------------------------------------------------------------------------
Write-Step 'Secrets (.env)'

$envFile = Join-Path $Root '.env'
if (-not (Test-Path $envFile)) {
    (Get-Content (Join-Path $Root '.env.example') -Raw) `
        -replace '(?m)^WEBUI_SECRET_KEY=.*$', "WEBUI_SECRET_KEY=$(New-Secret)" `
        -replace '(?m)^SEARXNG_SECRET=.*$', "SEARXNG_SECRET=$(New-Secret)" `
        -replace '(?m)^CHAT_ARCHIVE_DIR=.*$', "CHAT_ARCHIVE_DIR=$(Join-Path $InstallDir 'chat-archive')" |
        Set-Content -Path $envFile -Encoding ascii
    Write-Ok '.env created with new random secrets'
} else {
    Write-Ok '.env already exists (kept)'
}

if ($Rebrand) {
    Write-Step 'Building the de-branded Open WebUI image'
    if (-not (docker image ls -q local-ai-webui:latest)) {
        docker build --pull -t local-ai-webui (Join-Path $Root 'open-webui-custom')
        if ($LASTEXITCODE -ne 0) { Stop-Install 'The rebrand build failed. Re-run without -Rebrand.' }
    }
    $settings = Get-Content $envFile -Raw
    if ($settings -notmatch '(?m)^OPENWEBUI_IMAGE=local-ai-webui\r?$') {
        $settings -replace '(?m)^OPENWEBUI_IMAGE=[^\r\n]*', 'OPENWEBUI_IMAGE=local-ai-webui' |
            Set-Content -Path $envFile -Encoding ascii -NoNewline
    }
    Write-Ok 'using image local-ai-webui'
}

# ---------------------------------------------------------------------------------------------
Write-Step 'Containers'

# Let Compose report name conflicts without removing unrelated containers.
# Brings up Tor first (everything waits for it), then the services on the locked-down network.
docker compose --project-directory $Root up -d
if ($LASTEXITCODE -ne 0) { Stop-Install 'docker compose failed. If Tor did not become healthy, check: docker logs tor' }

Write-Host '  waiting for Open WebUI (the first start can take a few minutes)...'
if (-not (Wait-Url 'http://127.0.0.1:3000/health' 600)) { Stop-Install 'Open WebUI did not come up. Check: docker logs open-webui' }

docker exec open-webui sh -c 'test -f /app/backend/data/models/bge-reranker-base/model.safetensors && test -d /app/backend/data/cache/whisper/models/models--Systran--faster-whisper-small'
if ($LASTEXITCODE -ne 0) {
    docker cp (Join-Path $Root 'scripts\fetch-models.py') open-webui:/tmp/fetch-models.py
    if ($LASTEXITCODE -ne 0) { Stop-Install 'Could not copy model installer.' }
    docker exec open-webui python3 /tmp/fetch-models.py
    if ($LASTEXITCODE -ne 0) { Stop-Install 'Downloading the reranker / whisper models failed; check the internet connection and re-run.' }
    docker restart open-webui | Out-Null
    if (-not (Wait-Url 'http://127.0.0.1:3000/health' 300)) { Stop-Install 'Open WebUI did not come back after restart. Check: docker logs open-webui' }
} else { Write-Ok 'reranker and whisper already present' }
Write-Ok 'containers running'

# Add-ons (the "Save & erase" button). They belong to the admin account, so on a fresh install this
# waits until the account exists; run scripts\install-functions.ps1 after creating it.
$addonsPending = $false
$checkAddons = @'
import sqlite3
db = sqlite3.connect('file:/app/backend/data/webui.db?mode=ro', uri=True)
ids = {row[0] for row in db.execute('select id from function')}
print(int({'save_and_erase', 'tor_only'} <= ids))
'@
$installed = $checkAddons | docker exec -i open-webui python3 -
if ($LASTEXITCODE -ne 0) { Stop-Install 'Could not check installed add-ons.' }
if ($installed -eq '1') {
    Write-Ok 'Open WebUI add-ons already installed (run scripts\install-functions.ps1 to update)'
} else {
    & (Join-Path $Root 'scripts\install-functions.ps1') | Out-Null
    if ($LASTEXITCODE -eq 0) { Write-Ok 'Open WebUI add-ons installed' }
    elseif ($LASTEXITCODE -eq 2) { $addonsPending = $true; Write-Note 'Create your account first (see Next below).' }
    else { Stop-Install 'Open WebUI add-on installation failed.' }
}

# ---------------------------------------------------------------------------------------------
Write-Step 'Ollama models'

$models = @('qwen3.5:9b', 'nomic-embed-text')
if (-not $SkipReportModel) { $models += 'gpt-oss:20b' }
if ($WithAbliterated) { $models += 'huihui_ai/qwen3.5-abliterated:9b' }
$have = (& $OllamaExe list) -join "`n"
foreach ($m in $models) {
    if ($have -match [regex]::Escape($m)) { Write-Ok "$m already pulled"; continue }
    Write-Host "  pulling $m ..."
    & $OllamaExe pull $m
    if ($LASTEXITCODE -ne 0) { Stop-Install "Pulling $m failed. Re-run to resume the download." }
}

# ---------------------------------------------------------------------------------------------
Write-Step 'Research agent'

$agentDir = Join-Path $Root 'research-agent'
$venvPy = Join-Path $agentDir '.venv\Scripts\python.exe'
if (-not $python) {
    Write-Note 'skipped (no Python 3.12)'
} else {
    if (-not (Test-Path $venvPy)) { & $python[0] $python[1] -m venv (Join-Path $agentDir '.venv') }
    & $venvPy -m pip install --disable-pip-version-check --quiet -r (Join-Path $agentDir 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { Stop-Install 'Installing the research agent packages failed.' }
    Write-Ok 'virtual environment ready'
}

# ---------------------------------------------------------------------------------------------
Write-Step 'Local coding'
if ($SkipCoding) { Write-Note 'skipped (-SkipCoding)' }
else {
    & (Join-Path $Root 'scripts\install-coding.ps1')
    Write-Ok 'opencode ready'
}

Write-Step 'Health check'

$checks = [ordered]@{
    'Ollama'     = 'http://127.0.0.1:11434/api/version'
    'Open WebUI' = 'http://127.0.0.1:3000/health'
    'SearXNG'    = 'http://127.0.0.1:8888/search?q=test&format=json'
    'Docling'    = 'http://127.0.0.1:5001/health'
    'Kokoro'     = 'http://127.0.0.1:8880/v1/audio/voices'
}
$failed = 0
$stackMode = (Get-Content $envFile | Where-Object { $_ -match '^STACK_MODE=' }) -replace '^STACK_MODE=', ''
if ($stackMode -eq 'direct') { Write-Note 'Direct mode: Tor is off (switch with .\stack-mode.ps1 tor)' }
elseif ((docker inspect tor --format '{{.State.Health.Status}}') -eq 'healthy') { Write-Ok 'Tor mode: web traffic leaves through Tor only' }
else { Write-Host '  FAIL  Tor (docker logs tor)' -ForegroundColor Red; $failed++ }
foreach ($k in $checks.Keys) {
    if (Wait-Url $checks[$k] 60) { Write-Ok $k } else { Write-Host "  FAIL  $k ($($checks[$k]))" -ForegroundColor Red; $failed++ }
}

Write-Host ''
if ($failed -eq 0) {
    Write-Host 'Done.' -ForegroundColor Green
} else {
    Write-Host "$failed service(s) not answering yet; they may still be starting. Re-run to check again." -ForegroundColor Yellow
}
Write-Host @"

Next:
  1. Open http://localhost:3000 and create your account (the first account becomes the admin).$(if ($addonsPending) { "`n     Then run: .\scripts\install-functions.ps1   (adds the Save & erase button)" })
  2. Research from a terminal:
       cd "$agentDir"
       .\.venv\Scripts\python.exe -m research_agent "your question"
  3. New terminals pick up the OLLAMA_* settings; restart Ollama once (tray > Quit, then Start menu) so it does too.
"@
