[CmdletBinding()]
param([string]$TaskName = "YouTubeAgent3Worker")

$ErrorActionPreference = "Stop"
$task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($null -eq $task) {
    Write-Output "Task '$TaskName' is not installed."
    exit 0
}
if ($task.State -eq "Running") {
    Stop-ScheduledTask -TaskName $TaskName
    $deadline = (Get-Date).AddSeconds(30)
    do {
        Start-Sleep -Milliseconds 500
        $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        if ($null -eq $task) {
            break
        }
    } while ($task.State -eq "Running" -and (Get-Date) -lt $deadline)

    if ($null -ne $task -and $task.State -eq "Running") {
        throw "Task '$TaskName' did not stop within 30 seconds. It was not unregistered."
    }
}
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
Write-Output "Stopped and removed task '$TaskName'. Database and project files were left untouched."
