<#
.SYNOPSIS
  Start a Clari5 research session: Claude with web access, Deep Investigation as the start point.

.DESCRIPTION
  Sets CLARI5_ROLE=research, which the guard hook (.claude\hooks\guard.py) needs to allow WebSearch and
  WebFetch. Starts Claude in this project. With a topic, the session opens with a Deep Investigation of it
  (research1 skill); findings are kept in the Obsidian vault under ..\vault\Research\.
  The session has no evidence tools and never writes to the Store. Keys in ..\data\.env are not passed on.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\research.ps1 "real-time payments fraud in India"
#>
param(
    [string]$Topic = ""
)

$ErrorActionPreference = "Stop"
$project = Split-Path -Parent $PSScriptRoot
Set-Location $project

if (-not (Get-Command claude -ErrorAction SilentlyContinue)) {
    Write-Error "claude CLI not found. See the setup guide, Claude Code section."
}

$vault = Join-Path (Split-Path -Parent $project) "vault\Research"
New-Item -ItemType Directory -Force $vault | Out-Null

$env:CLARI5_ROLE = "research"
Remove-Item Env:CLARI5_RUN_KEY -ErrorAction SilentlyContinue
# Same prefixes the Python steps strip (SECRET_ENV_PREFIXES in clari5/claude/__init__.py).
Get-ChildItem Env: | Where-Object { $_.Name -match '^(OPENROUTER|EXTRACT|SEARCH|SMTP|TEAMS|PERPLEXITY|GEMINI)_' } | ForEach-Object {
    Remove-Item "Env:$($_.Name)" -ErrorAction SilentlyContinue
}

if ($Topic.Trim() -ne "") {
    & claude --model opus "Use the research1 skill: deep investigation of $Topic. Keep the vault under ../vault/Research/."
} else {
    & claude --model opus
}
exit $LASTEXITCODE
