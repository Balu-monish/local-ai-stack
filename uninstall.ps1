<#
.SYNOPSIS
  Stops and removes the stack's containers. Data and models are kept unless asked otherwise.

.PARAMETER RemoveData
  Also delete Open WebUI's data volume (accounts, chats, uploaded documents, settings) and the SearXNG cache.

.NOTES
  Ollama and its models are not touched. To remove them: uninstall Ollama in Settings > Apps,
  then delete the models folder (OLLAMA_MODELS) and the OLLAMA_* user environment variables.
#>
[CmdletBinding()]
param([switch]$RemoveData)

$Root = $PSScriptRoot

if ($RemoveData) {
    $answer = Read-Host 'This deletes all chats, accounts, documents and settings in Open WebUI. Type DELETE to confirm'
    if ($answer -ne 'DELETE') { Write-Host 'Cancelled.'; exit 1 }
    docker compose --project-directory $Root down --volumes
} else {
    docker compose --project-directory $Root down
}

docker image rm local-ai-webui local-ai-tor 2>$null | Out-Null
Write-Host 'Containers removed.' $(if (-not $RemoveData) { 'Data volumes kept (re-run install.ps1 to bring everything back).' })
