<#
.SYNOPSIS
  Adds or updates the stack's Open WebUI add-ons (e.g. "Save & erase"). install.ps1 runs this;
  run it yourself after creating your account if the installer said so, or after editing an add-on.
#>
$Root = Split-Path $PSScriptRoot -Parent
docker exec -u 0 open-webui rm -rf /tmp/functions | Out-Null
docker cp (Join-Path $Root 'open-webui-functions') open-webui:/tmp/functions | Out-Null
docker cp (Join-Path $PSScriptRoot 'install-functions.py') open-webui:/tmp/install-functions.py | Out-Null
$archive = (Get-Content (Join-Path $Root '.env') -ErrorAction SilentlyContinue | Where-Object { $_ -match '^CHAT_ARCHIVE_DIR=' }) -replace '^CHAT_ARCHIVE_DIR=', ''
if (-not $archive) { $archive = 'D:\AI\chat-archive' }
docker exec -e "CHAT_ARCHIVE_DIR=$archive" -w /app/backend open-webui python3 /tmp/install-functions.py
$code = $LASTEXITCODE
docker exec -u 0 open-webui rm -rf /tmp/functions /tmp/install-functions.py | Out-Null
exit $code
