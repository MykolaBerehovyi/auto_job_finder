param(
    [ValidateSet('Install', 'Status', 'Disable', 'Enable')]
    [string]$Action = 'Install',
    [ValidatePattern('^([01][0-9]|2[0-3]):[0-5][0-9]$')]
    [string]$Time = '06:00'
)

$ErrorActionPreference = 'Stop'
$taskName = 'WorkuaDailyApplications'
$taskRoot = [System.IO.Path]::GetFullPath($PSScriptRoot)
$taskPython = Join-Path $taskRoot '.venv\Scripts\pythonw.exe'
$taskMain = Join-Path $taskRoot 'main.py'

function Show-WorkuaTask {
    $savedTask = Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction Stop
    $taskInfo = $savedTask | Get-ScheduledTaskInfo
    [pscustomobject]@{
        TaskName = $savedTask.TaskName
        State = $savedTask.State
        NextRun = $taskInfo.NextRunTime
        LastRun = $taskInfo.LastRunTime
        LastResult = $taskInfo.LastTaskResult
        Execute = $savedTask.Actions.Execute
        Arguments = $savedTask.Actions.Arguments
        WorkingDirectory = $savedTask.Actions.WorkingDirectory
        TimeZone = (Get-TimeZone).Id
    } | Format-List
}

if ($Action -eq 'Status') {
    Show-WorkuaTask
    exit 0
}

$existingTask = Get-ScheduledTask -TaskName $taskName -TaskPath '\' -ErrorAction SilentlyContinue
if ($existingTask -and $existingTask.Actions.WorkingDirectory -ne $taskRoot) {
    throw "Task $taskName belongs to a different project; refusing to overwrite it."
}

if ($Action -eq 'Disable') {
    Disable-ScheduledTask -TaskName $taskName -TaskPath '\' | Out-Null
    Show-WorkuaTask
    exit 0
}
if ($Action -eq 'Enable') {
    Enable-ScheduledTask -TaskName $taskName -TaskPath '\' | Out-Null
    Show-WorkuaTask
    exit 0
}

if (-not (Test-Path -LiteralPath $taskPython -PathType Leaf)) {
    throw "Python is missing: $taskPython. Follow README.md installation steps."
}
if (-not (Test-Path -LiteralPath $taskMain -PathType Leaf)) {
    throw "Bot entry point is missing: $taskMain"
}

$taskAt = [datetime]::Today.Add([timespan]::ParseExact($Time, 'hh\:mm', [Globalization.CultureInfo]::InvariantCulture))
if ($taskAt -le [datetime]::Now) { $taskAt = $taskAt.AddDays(1) }
$taskAction = New-ScheduledTaskAction -Execute $taskPython `
    -Argument ('-X utf8 -u "{0}" --mode civilian --unattended' -f $taskMain) `
    -WorkingDirectory $taskRoot
$taskTrigger = New-ScheduledTaskTrigger -Daily -At $taskAt
# The cmdlet may serialize -At as UTC. A boundary without Z/offset follows
# the computer's local wall clock, including daylight-saving transitions.
$taskTrigger.StartBoundary = $taskAt.ToString('yyyy-MM-ddTHH:mm:ss', [Globalization.CultureInfo]::InvariantCulture)
$taskSettings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew `
    -StartWhenAvailable -WakeToRun -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1)
$taskIdentity = [System.Security.Principal.WindowsIdentity]::GetCurrent()
$taskPrincipal = New-ScheduledTaskPrincipal -UserId $taskIdentity.User.Value `
    -LogonType Interactive -RunLevel Limited
$taskDefinition = New-ScheduledTask -Action $taskAction -Trigger $taskTrigger `
    -Settings $taskSettings -Principal $taskPrincipal `
    -Description 'Daily Work.ua applications with the civilian AI exclusions; project logs, no interactive console.'
Register-ScheduledTask -TaskName $taskName -TaskPath '\' -InputObject $taskDefinition -Force | Out-Null

$taskLogDirectory = Join-Path $taskRoot 'logs'
New-Item -ItemType Directory -Path $taskLogDirectory -Force | Out-Null
Export-ScheduledTask -TaskName $taskName -TaskPath '\' | Set-Content `
    -LiteralPath (Join-Path $taskLogDirectory 'daily-task.xml') -Encoding Unicode
Write-Output "Daily applications installed for $Time local time. No job was started now."
Show-WorkuaTask
