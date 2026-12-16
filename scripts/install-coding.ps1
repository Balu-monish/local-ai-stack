# Phase 6: opencode with local Ollama models and the coding rules. Safe to re-run.
#   .\scripts\install-coding.ps1
$ErrorActionPreference = "Stop"
$repo = Split-Path $PSScriptRoot -Parent
$dest = Join-Path $env:USERPROFILE ".config\opencode"

if (-not (Get-Command opencode -ErrorAction SilentlyContinue)) {
    Write-Host "Installing opencode (npm package @opencode/cli)..."
    npm install -g @opencode/cli
    if ($LASTEXITCODE -ne 0) { throw "npm install failed" }
}

New-Item -ItemType Directory -Force $dest | Out-Null
foreach ($f in "opencode.jsonc", "AGENTS.md") {
    $src = Join-Path $repo "coding\$f"
    $dst = Join-Path $dest $f
    if ((Test-Path $dst) -and ((Get-FileHash $dst).Hash -ne (Get-FileHash $src).Hash)) {
        Copy-Item $dst "$dst.bak" -Force
        Write-Host "Existing $f saved as $f.bak"
    }
    Copy-Item $src $dst -Force
    Write-Host "Installed $dst"
}

# No free hosted models in the model list; don't pick up other coding assistants' rule files or skills
foreach ($v in "OPENCODE_DISABLE_FREE_MODELS", "OPENCODE_DISABLE_CLAUDE_CODE") {
    [Environment]::SetEnvironmentVariable($v, "1", "User")
    Set-Item "env:$v" "1"
}

# The background service reads config and environment at startup
opencode service restart 2>$null | Out-Null
Write-Host "Done. Start it in a project folder with: opencode"
