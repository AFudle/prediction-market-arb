# Registers a Windows Scheduled Task that runs the 24 hour capture once from
# this repo directory at the given time. Usage (from an elevated or normal
# PowerShell prompt, either works for a per-user task):
#   .\install_capture_task.ps1 -Time "2026-09-05T08:00" -Pairs pairs_draft.csv
# Remove with: Unregister-ScheduledTask -TaskName PredictionMarketCapture -Confirm:$false
param(
    [Parameter(Mandatory = $true)][string]$Time,
    [string]$TaskName = "PredictionMarketCapture",
    [int]$Hours = 24,
    [string]$Pairs = "pairs.csv"
)

$repo = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = (Get-Command python).Source
$start = [datetime]::Parse($Time)
if ($start -lt (Get-Date)) {
    throw "Start time $start is in the past"
}

# PYTHONIOENCODING keeps console output utf-8 when the task runs without a terminal;
# -u makes stdout.txt fill in as the run goes instead of at exit.
$cmd = "/c set PYTHONIOENCODING=utf-8 && `"$python`" -u 01_capture.py --pairs $Pairs --hours $Hours >> data\raw\capture\stdout.txt 2>&1"
New-Item -ItemType Directory -Force (Join-Path $repo "data\raw\capture") | Out-Null

$action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument $cmd -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -Once -At $start
# Default task settings stop a task after 72 hours and kill it if the laptop goes
# on battery; both are turned off so a 24 hour run is not cut short.
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Hours ($Hours + 2)) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Force | Out-Null
Write-Host "Registered task '$TaskName' to run '$cmd' in $repo at $start"
Write-Host "Set KALSHI_KEY_ID and KALSHI_PRIVATE_KEY_PATH as user environment variables first if the Kalshi WS leg is wanted."
