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

# Token shared by the "Research" add-on and scripts\start-research-runner.ps1; created on first use
$envFile = Join-Path $Root '.env'
$latin1 = [Text.Encoding]::GetEncoding(28591)   # reads and writes every byte unchanged
$text = if (Test-Path $envFile) { [IO.File]::ReadAllText($envFile, $latin1) } else { '' }
$token = if ($text -match '(?m)^RESEARCH_RUNNER_TOKEN=([^\r\n]*)') { $Matches[1].Trim() } else { '' }
if (-not $token -and $text) {
    $bytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $token = ($bytes | ForEach-Object { $_.ToString('x2') }) -join ''
    if ($text -match '(?m)^RESEARCH_RUNNER_TOKEN=') {
        $text = $text -replace '(?m)^RESEARCH_RUNNER_TOKEN=[^\r\n]*', "RESEARCH_RUNNER_TOKEN=$token"
    } else {
        if (-not $text.EndsWith("`n")) { $text += "`r`n" }
        $text += "RESEARCH_RUNNER_TOKEN=$token`r`n"
    }
    [IO.File]::WriteAllText($envFile, $text, $latin1)
    Write-Host 'Created RESEARCH_RUNNER_TOKEN in .env (restart the research runner if it is running)'
}

# The token is passed by name only, so it never appears on a command line
$env:RESEARCH_RUNNER_TOKEN = $token
docker exec -e "CHAT_ARCHIVE_DIR=$archive" -e RESEARCH_RUNNER_TOKEN -w /app/backend open-webui python3 /tmp/install-functions.py
$code = $LASTEXITCODE
Remove-Item Env:RESEARCH_RUNNER_TOKEN -ErrorAction SilentlyContinue
docker exec -u 0 open-webui rm -rf /tmp/functions /tmp/install-functions.py | Out-Null
exit $code
