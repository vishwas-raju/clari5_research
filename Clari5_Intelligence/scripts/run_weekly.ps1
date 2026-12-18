<#
.SYNOPSIS
  One step of the Clari5 weekly run, for Windows Task Scheduler.

.DESCRIPTION
  Sunday 20:30  run_weekly.ps1 -Step check
  Sunday 21:00  run_weekly.ps1 -Step run
  Monday 04:00  run_weekly.ps1 -Step resume
  Monday 07:00  run_weekly.ps1 -Step late-check
  Monday 07:05  run_weekly.ps1 -Step archive

  Output goes to <data>\runs\<step>-<yyyyMMdd-HHmm>.log. The script calls the package with
  "python -m clari5" because some machines block unsigned .exe shims (Windows App Control).
  Keys stay in <data>\.env and are read by Python only.

.EXAMPLE
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_weekly.ps1 -Step run
#>
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("check", "run", "resume", "late-check", "archive", "status")]
    [string]$Step,
    [string]$DataDir = "",
    [string]$By = "scheduler"
)

$ErrorActionPreference = "Stop"
$project = Split-Path -Parent $PSScriptRoot
Set-Location $project

if ($DataDir -eq "") { $DataDir = Join-Path (Split-Path -Parent $project) "data" }
$runs = Join-Path $DataDir "runs"
New-Item -ItemType Directory -Force $runs | Out-Null
$log = Join-Path $runs ("{0}-{1}.log" -f $Step, (Get-Date -Format "yyyyMMdd-HHmm"))

# Use the project's own environment, not one inherited from another tool.
Remove-Item Env:VIRTUAL_ENV -ErrorAction SilentlyContinue
$env:PYTHONIOENCODING = "utf-8"

$cliArgs = @("run", "--no-sync", "python", "-m", "clari5", "--data-dir", $DataDir, $Step)
if ($Step -in @("run", "resume")) { $cliArgs += @("--by", $By) }

"[{0}] clari5 {1} started" -f (Get-Date -Format s), $Step | Out-File -FilePath $log -Encoding utf8
& uv @cliArgs *>> $log
$code = $LASTEXITCODE
"[{0}] clari5 {1} exit code {2}" -f (Get-Date -Format s), $Step, $code | Out-File -FilePath $log -Encoding utf8 -Append
exit $code
