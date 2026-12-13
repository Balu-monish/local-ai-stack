<#
.SYNOPSIS
  Checks that no container can reach the internet except through Tor. Run after every update.
#>
$Root = Split-Path $PSScriptRoot -Parent
$test = Join-Path $PSScriptRoot 'egress-test.py'
$bad = 0
$mode = (Get-Content (Join-Path $Root '.env') -ErrorAction SilentlyContinue | Where-Object { $_ -match '^STACK_MODE=' }) -replace '^STACK_MODE=', ''
if (-not $mode) { $mode = 'tor' }

if ($mode -eq 'tor') {
    Write-Host 'Mode: TOR (checking that the only way out is Tor)'
    $tor = docker exec tor curl -s --max-time 60 --socks5-hostname 127.0.0.1:9050 https://check.torproject.org/api/ip
    Write-Host "tor: $tor"
    if ($tor -notmatch '"IsTor":true') { $bad++ }
    $containers = 'open-webui', 'searxng', 'docling', 'kokoro'
} else {
    Write-Host 'Mode: DIRECT (Open WebUI and SearXNG use your normal connection; checking the rest stay offline)' -ForegroundColor Yellow
    $containers = 'docling', 'kokoro'
}

foreach ($c in $containers) {
    Write-Host "${c}:"
    docker cp $test "${c}:/tmp/egress-test.py" | Out-Null
    $out = docker exec $c sh -c 'python3 /tmp/egress-test.py 2>/dev/null || python /tmp/egress-test.py'
    $out | ForEach-Object { Write-Host $_ }
    docker exec -u 0 $c rm -f /tmp/egress-test.py 2>$null | Out-Null
    if (-not ($out -match '^RESULT: ok')) { $bad++ }
}

# Nothing but the gateway may publish ports, and only on 127.0.0.1
$exposed = docker ps --format '{{.Names}} {{.Ports}}' | Where-Object { $_ -match '0\.0\.0\.0:|\[::\]:' }
if ($exposed) { Write-Host "Published on all interfaces: $exposed" -ForegroundColor Red; $bad++ }

if ($bad -eq 0) { Write-Host $(if ($mode -eq 'tor') { "`nAll good: the only way out is Tor." } else { "`nAll good for direct mode." }) -ForegroundColor Green; exit 0 }
Write-Host "`n$bad problem(s) found." -ForegroundColor Red; exit 1
