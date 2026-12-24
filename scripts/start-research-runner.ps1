<#
.SYNOPSIS
  Starts the research runner, so the "Research" model in Open WebUI can start runs.
  Keep the window open; Ctrl+C stops the runner and any run in progress.
#>
$agent = Join-Path (Split-Path $PSScriptRoot -Parent) 'research-agent'
$python = Join-Path $agent '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { Write-Host 'No research agent environment yet: run install.ps1 first.' -ForegroundColor Red; exit 1 }
Push-Location $agent
try { & $python -m research_agent.runner } finally { Pop-Location }
exit $LASTEXITCODE
