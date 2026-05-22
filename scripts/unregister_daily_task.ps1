<#
.SYNOPSIS
  Remove the AutoDev Outreach daily-send scheduled task.
#>

param(
    [string]$TaskName = 'AutoDevOutreachDailySend'
)

if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Output "Removed scheduled task: $TaskName"
} else {
    Write-Output "No scheduled task named '$TaskName' is registered."
}
