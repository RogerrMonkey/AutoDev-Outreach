<#
.SYNOPSIS
  Register the AutoDev Outreach daily send as a Windows Scheduled Task.

.DESCRIPTION
  Creates (or replaces) a scheduled task named "AutoDevOutreachDailySend"
  that runs scripts\daily_send.ps1 at 11:00 AM, Monday-Friday.

  Settings:
    - Runs only when the current user is logged on (no admin / no stored
      password required).
    - StartWhenAvailable: if the PC is asleep at 11:00, the task fires as
      soon as the machine is available again that day.
    - DontStopIfGoingOnBatteries: keeps running on a laptop unplugged.
    - Hidden from the system tray and runs with the lowest priority that
      still gets CPU.

  Re-run this script to update the task definition; the existing task is
  unregistered first.

.PARAMETER Time
  24-hour HH:mm string. Default: "11:00".

.PARAMETER TaskName
  Scheduled task name. Default: "AutoDevOutreachDailySend".

.EXAMPLE
  # Register at default 11:00 AM:
  .\scripts\register_daily_task.ps1

.EXAMPLE
  # Register at a different time:
  .\scripts\register_daily_task.ps1 -Time "09:30"
#>

param(
    [string]$Time = '11:00',
    [string]$TaskName = 'AutoDevOutreachDailySend'
)

$ErrorActionPreference = 'Stop'

$ProjectRoot   = (Get-Item $PSScriptRoot).Parent.FullName
$RunnerScript  = Join-Path $ProjectRoot 'scripts\daily_send.ps1'

if (-not (Test-Path $RunnerScript)) {
    throw "Runner script not found: $RunnerScript"
}

# Drop any existing task so this script is safe to re-run.
if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Write-Output "Existing task '$TaskName' found - removing before re-register..."
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
}

# The action: run powershell with bypass policy, calling our runner.
$Action = New-ScheduledTaskAction `
    -Execute  'powershell.exe' `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$RunnerScript`"" `
    -WorkingDirectory $ProjectRoot

# Trigger: weekly on Mon-Fri at the requested time.
$Trigger = New-ScheduledTaskTrigger `
    -Weekly `
    -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday `
    -At $Time

# Settings: skip-if-asleep, run when available, allow on battery, modest timeout.
$Settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -DontStopIfGoingOnBatteries `
    -AllowStartIfOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2) `
    -MultipleInstances IgnoreNew `
    -Hidden:$false

# Run as the current user, only when logged on (no stored password needed).
$Principal = New-ScheduledTaskPrincipal `
    -UserId   "$env:USERDOMAIN\$env:USERNAME" `
    -LogonType Interactive `
    -RunLevel Limited

Register-ScheduledTask `
    -TaskName    $TaskName `
    -Description 'AutoDev Outreach: send pending emails and scan replies (Mon-Fri)' `
    -Action      $Action `
    -Trigger     $Trigger `
    -Settings    $Settings `
    -Principal   $Principal | Out-Null

Write-Output ""
Write-Output "Registered scheduled task: $TaskName"
Write-Output "  Trigger:  weekly, Mon-Fri at $Time"
Write-Output "  Runner:   $RunnerScript"
Write-Output "  Logs:     $ProjectRoot\logs\daily_send_<date>.log"
Write-Output ""
Write-Output "Manage from PowerShell:"
Write-Output "  Get-ScheduledTask -TaskName $TaskName"
Write-Output "  Start-ScheduledTask -TaskName $TaskName    # run now (manual test)"
Write-Output "  Unregister-ScheduledTask -TaskName $TaskName -Confirm:`$false"
