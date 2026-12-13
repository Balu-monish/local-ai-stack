<#
.SYNOPSIS
  Switch the stack between Tor mode and direct mode, or show the current mode.

.DESCRIPTION
  tor     All web traffic (SearXNG searches, Open WebUI page fetches, research agent) goes through Tor,
          and only through Tor: the containers have no other route out, and the research agent refuses
          to run if Tor isn't working.
  direct  Web traffic uses your normal connection (faster, more search engines answer). Tor is stopped.
  status  Show the current mode and check it.

  Ollama never goes online in either mode. Your browser and other apps are not affected.

.EXAMPLE
  .\stack-mode.ps1 tor
  .\stack-mode.ps1 direct
  .\stack-mode.ps1            # status
#>
param([ValidateSet('tor', 'direct', 'status')][string]$Mode = 'status')

$Root = $PSScriptRoot
$envFile = Join-Path $Root '.env'
if (-not (Test-Path $envFile)) { Write-Host 'No .env yet: run install.ps1 first.' -ForegroundColor Red; exit 1 }

function Get-Mode {
    $line = Get-Content $envFile | Where-Object { $_ -match '^STACK_MODE=' } | Select-Object -First 1
    if ($line) { ($line -split '=', 2)[1].Trim() } else { 'tor' }
}

function Set-EnvValue($name, $value) {
    $text = Get-Content $envFile -Raw
    if ($text -match "(?m)^$name=") { $text = $text -replace "(?m)^$name=.*$", "$name=$value" }
    else { $text = $text.TrimEnd() + "`r`n$name=$value`r`n" }
    Set-Content -Path $envFile -Value $text -NoNewline -Encoding ascii
}

if ($Mode -eq 'status') {
    $current = Get-Mode
    $color = if ($current -eq 'tor') { 'Green' } else { 'Yellow' }
    Write-Host "Mode: $($current.ToUpper())" -ForegroundColor $color
    if ($current -eq 'tor') {
        $tor = docker inspect tor --format '{{.State.Health.Status}}' 2>$null
        Write-Host "Tor container: $(if ($tor) { $tor } else { 'not running' })"
        Write-Host 'Run .\scripts\check-privacy.ps1 for the full check.'
    } else {
        Write-Host 'Web traffic uses your normal connection. Switch back with: .\stack-mode.ps1 tor'
    }
    exit 0
}

Write-Host "Switching to $($Mode.ToUpper()) mode..." -ForegroundColor Cyan
Set-EnvValue 'STACK_MODE' $Mode
# COMPOSE_FILE makes every "docker compose" command in this folder use the same mode
Set-EnvValue 'COMPOSE_FILE' $(if ($Mode -eq 'tor') { 'docker-compose.yml' } else { 'docker-compose.yml;docker-compose.direct.yml' })

docker compose --project-directory $Root up -d --remove-orphans 2>&1 | Where-Object { $_ -match 'Recreate|Start|Stop|Remov|Error|error' } | ForEach-Object { "  $_" }
if ($LASTEXITCODE -ne 0) { Write-Host 'docker compose failed; see above.' -ForegroundColor Red; exit 1 }

Write-Host '  waiting for Open WebUI...'
for ($i = 0; $i -lt 60; $i++) {
    if ((curl.exe -s -o NUL -w '%{http_code}' -m 3 http://127.0.0.1:3000/health) -eq '200') { break }
    Start-Sleep 3
}

if ($Mode -eq 'tor') {
    & (Join-Path $Root 'scripts\check-privacy.ps1')
    if ($LASTEXITCODE -ne 0) { Write-Host "`nTOR MODE IS NOT SAFE: see the problems above." -ForegroundColor Red; exit 1 }
    Write-Host "`nTOR MODE: all web traffic goes through Tor, and only through Tor." -ForegroundColor Green
} else {
    Write-Host "`nDIRECT MODE: web traffic uses your normal connection. Switch back with: .\stack-mode.ps1 tor" -ForegroundColor Yellow
}
