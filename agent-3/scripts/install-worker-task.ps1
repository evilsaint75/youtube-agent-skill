[CmdletBinding()]
param(
    [string]$TaskName = "YouTubeAgent3Worker",
    [string]$PythonPath = "$PSScriptRoot\..\mcp-server\.venv\Scripts\python.exe",
    [string]$DatabasePath = "$env:LOCALAPPDATA\YouTubeAgent3\agent3.sqlite3",
    [string]$ProjectDirectory = "$PSScriptRoot\..\mcp-server",
    [string]$LogDirectory = "$env:LOCALAPPDATA\YouTubeAgent3\logs",
    [ValidateRange(0.1, 60)][double]$PollSeconds = 2
)

$ErrorActionPreference = "Stop"
$PythonPath = [System.IO.Path]::GetFullPath($PythonPath)
$DatabasePath = [System.IO.Path]::GetFullPath($DatabasePath)
$ProjectDirectory = [System.IO.Path]::GetFullPath($ProjectDirectory)
$LogDirectory = [System.IO.Path]::GetFullPath($LogDirectory)
$RunnerPath = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot "run-worker-supervisor.ps1"))

if (-not (Test-Path -LiteralPath $PythonPath -PathType Leaf)) {
    throw "Virtual-environment Python not found. Install the project first or pass -PythonPath."
}
if (-not (Test-Path -LiteralPath $ProjectDirectory -PathType Container)) {
    throw "Project directory not found: $ProjectDirectory"
}
& $PythonPath -c "import youtube_agent.cli" 
if ($LASTEXITCODE -ne 0) {
    throw "youtube_agent is not importable from $PythonPath. Install agent-3/mcp-server into that environment."
}
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $DatabasePath), $LogDirectory | Out-Null

function ConvertTo-TaskArgument([string]$Value) {
    return '"' + $Value.Replace('"', '\"') + '"'
}
$arguments = @(
    "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
    (ConvertTo-TaskArgument $RunnerPath),
    "-PythonPath", (ConvertTo-TaskArgument $PythonPath),
    "-DatabasePath", (ConvertTo-TaskArgument $DatabasePath),
    "-WorkingDirectory", (ConvertTo-TaskArgument $ProjectDirectory),
    "-LogDirectory", (ConvertTo-TaskArgument $LogDirectory),
    "-PollSeconds", "$PollSeconds"
) -join " "

$action = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -Argument $arguments -WorkingDirectory $ProjectDirectory
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description "Local YouTube Agent 3 worker; runs only under the installing user's interactive session." -Force | Out-Null
Start-ScheduledTask -TaskName $TaskName
Write-Output "Installed and started scheduled task '$TaskName'."
Write-Output "Logs: $LogDirectory"
Write-Output "Database: $DatabasePath"
