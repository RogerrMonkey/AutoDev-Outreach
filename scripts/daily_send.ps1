<#
.SYNOPSIS
  Daily AutoDev Outreach runner. Generates a small batch of new emails,
  sends pending emails up to the configured daily limit, then scans the
  inbox for replies. Designed to be called by Windows Task Scheduler at
  11:00 AM Mon-Fri.

.DESCRIPTION
  Sequence:
    1. `generate --max <GenerateCap>`  -> top up the pending queue
    2. `send`                          -> SMTP, capped at sending.max_emails_per_day
    3. `track`                         -> IMAP reply scan

  Notes:
    - Activates the project venv at .\.venv (falls back to system python).
    - Writes a date-stamped log file to .\logs\.
    - Exit code 0 when nothing happened (e.g. daily cap already hit) or all
      stages succeeded. Non-zero codes propagate from the CLI to surface real
      failures (auth errors, missing creds, etc.) in Task Scheduler history.

.PARAMETER DryRun
  Preview send without actually emailing. Generate and track still run normally.

.PARAMETER GenerateCap
  Max number of NEW emails to generate this run. Default 25 (gives a buffer
  above the 20/day send cap so a few generation failures still leave enough
  to send). Set to 0 to disable the generate step.

.NOTES
  Idempotent: the sender enforces its own daily cap, so a second invocation
  on the same day will simply send 0 and exit cleanly.
#>

param(
    [switch]$DryRun,
    [int]$GenerateCap = 25
)

$ErrorActionPreference = 'Continue'

# Resolve project root from this script's location: <root>\scripts\daily_send.ps1
$ProjectRoot = (Get-Item $PSScriptRoot).Parent.FullName
Set-Location $ProjectRoot

# Ensure logs directory exists.
$LogDir = Join-Path $ProjectRoot 'logs'
if (-not (Test-Path $LogDir)) {
    New-Item -ItemType Directory -Path $LogDir | Out-Null
}

$Stamp   = Get-Date -Format 'yyyy-MM-dd'
$LogFile = Join-Path $LogDir "daily_send_$Stamp.log"

function Write-Log([string]$msg) {
    $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')  $msg"
    Add-Content -Path $LogFile -Value $line -Encoding utf8
    Write-Output $line
}

# Pick the Python interpreter: prefer the project venv, fall back to system python.
$VenvPython = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
if (Test-Path $VenvPython) {
    $Python = $VenvPython
} else {
    $Python = 'python'
    Write-Log "WARN: .venv not found at $VenvPython - falling back to system 'python' on PATH"
}

Write-Log "===== AutoDev Outreach daily run started ====="
Write-Log "Project root: $ProjectRoot"
Write-Log "Python:       $Python"

# 1. Top up the pending queue with newly generated emails.
$generateExit = 0
if ($GenerateCap -gt 0) {
    $generateArgs = @('-m', 'autodev_outreach.cli', 'generate', '--max', "$GenerateCap")
    Write-Log "--> running: $Python $($generateArgs -join ' ')"
    & $Python @generateArgs *>&1 | Tee-Object -FilePath $LogFile -Append
    $generateExit = $LASTEXITCODE
    Write-Log "generate exit code: $generateExit"
} else {
    Write-Log "skipping generate step (GenerateCap=0)"
}

# 2. Send pending emails.
$sendArgs = @('-m', 'autodev_outreach.cli', 'send')
if ($DryRun) { $sendArgs += '--dry-run' }
Write-Log "--> running: $Python $($sendArgs -join ' ')"
& $Python @sendArgs *>&1 | Tee-Object -FilePath $LogFile -Append
$sendExit = $LASTEXITCODE
Write-Log "send exit code: $sendExit"

# 3. Reply tracker (always run, even if send had no work).
$trackArgs = @('-m', 'autodev_outreach.cli', 'track')
Write-Log "--> running: $Python $($trackArgs -join ' ')"
& $Python @trackArgs *>&1 | Tee-Object -FilePath $LogFile -Append
$trackExit = $LASTEXITCODE
Write-Log "track exit code: $trackExit"

Write-Log "===== AutoDev Outreach daily run finished ====="

# Surface a non-zero overall exit only if something genuinely failed.
if ($generateExit -ne 0) { exit $generateExit }
if ($sendExit -ne 0)     { exit $sendExit }
if ($trackExit -ne 0)    { exit $trackExit }
exit 0
