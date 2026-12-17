# Phase 6: opencode with local Ollama models and the coding rules. Safe to re-run.
#   .\scripts\install-coding.ps1
$ErrorActionPreference = "Stop"
$repo = Split-Path $PSScriptRoot -Parent
$dest = Join-Path $env:USERPROFILE ".config\opencode"
$changed = $false

if (-not (Get-Command opencode -ErrorAction SilentlyContinue)) {
    Write-Host "Installing opencode (npm package @opencode/cli)..."
    if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
        throw "Install Node.js with npm, or run install.ps1 -SkipCoding."
    }
    npm.cmd install -g @opencode/cli
    if ($LASTEXITCODE -ne 0) { throw "npm install failed" }
    $changed = $true
} else {
    Write-Host "opencode already installed"
}

New-Item -ItemType Directory -Force $dest | Out-Null
foreach ($f in "opencode.jsonc", "AGENTS.md") {
    $src = Join-Path $repo "coding\$f"
    $dst = Join-Path $dest $f
    if (Test-Path $dst) {
        if ((Get-FileHash $dst).Hash -eq (Get-FileHash $src).Hash) {
            Write-Host "$f already current"
            continue
        }
        if ($f -eq 'AGENTS.md') {
            $base = (Get-Content $src -Raw -Encoding UTF8).Replace("`r", "").TrimEnd()
            $local = [string](Get-Content $dst -Raw -Encoding UTF8)
            if (($local.Replace("`r", "") + "`n").StartsWith($base + "`n", [StringComparison]::Ordinal)) {
                Write-Host "AGENTS.md already current, keeping local additions"
                continue
            }
        }
        $backup = "$dst.bak"
        if (Test-Path $backup) { $backup = "$dst.$([guid]::NewGuid()).bak" }
        Copy-Item $dst $backup
        Write-Host "Existing $f saved as $backup"
    }
    Copy-Item $src $dst -Force
    $changed = $true
    Write-Host "Installed $dst"
}

# No free hosted models in the model list; don't pick up other coding assistants' rule files or skills
foreach ($v in "OPENCODE_DISABLE_FREE_MODELS", "OPENCODE_DISABLE_CLAUDE_CODE") {
    if ([Environment]::GetEnvironmentVariable($v, "User") -ne "1") {
        [Environment]::SetEnvironmentVariable($v, "1", "User")
        $changed = $true
    }
    Set-Item "env:$v" "1"
}

# The background service reads config and environment at startup
if ($changed) {
    opencode service restart | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Could not restart opencode. Run opencode service restart." }
} else {
    Write-Host "Settings already current, no restart needed"
}
Write-Host "Done. Start it in a project folder with: opencode"
