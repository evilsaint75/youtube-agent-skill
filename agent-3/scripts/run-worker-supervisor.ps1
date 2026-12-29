[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$PythonPath,
    [Parameter(Mandatory = $true)][string]$DatabasePath,
    [Parameter(Mandatory = $true)][string]$WorkingDirectory,
    [string]$LogDirectory = "$env:LOCALAPPDATA\YouTubeAgent3\logs",
    [ValidateRange(0.1, 60)][double]$PollSeconds = 2
)

$ErrorActionPreference = "Stop"
$PythonPath = [System.IO.Path]::GetFullPath($PythonPath)
$DatabasePath = [System.IO.Path]::GetFullPath($DatabasePath)
$WorkingDirectory = [System.IO.Path]::GetFullPath($WorkingDirectory)
$LogDirectory = [System.IO.Path]::GetFullPath($LogDirectory)

if (-not (Test-Path -LiteralPath $PythonPath -PathType Leaf)) {
    throw "Python executable not found: $PythonPath"
}
if (-not (Test-Path -LiteralPath $WorkingDirectory -PathType Container)) {
    throw "Project working directory not found: $WorkingDirectory"
}
New-Item -ItemType Directory -Force -Path $LogDirectory | Out-Null

function Add-BoundedLog([string]$Source, [string]$Destination) {
    if ((Test-Path -LiteralPath $Source) -and (Get-Item -LiteralPath $Source).Length -gt 0) {
        if ((Test-Path -LiteralPath $Destination) -and (Get-Item -LiteralPath $Destination).Length -gt 5MB) {
            Move-Item -LiteralPath $Destination -Destination "$Destination.1" -Force
        }
        Get-Content -LiteralPath $Source | Add-Content -LiteralPath $Destination
    }
    Remove-Item -LiteralPath $Source -Force -ErrorAction SilentlyContinue
}

$supervisorLog = Join-Path $LogDirectory "supervisor.log"
$delaySeconds = 2
while ($true) {
    Get-ChildItem -LiteralPath $LogDirectory -File -Filter "worker-*.log*" -ErrorAction SilentlyContinue |
        Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-30) } |
        Remove-Item -Force
    if ((Test-Path -LiteralPath $supervisorLog) -and (Get-Item -LiteralPath $supervisorLog).Length -gt 5MB) {
        Move-Item -LiteralPath $supervisorLog -Destination "$supervisorLog.1" -Force
    }

    $stamp = Get-Date -Format "yyyyMMdd-HHmmss-fff"
    $day = Get-Date -Format "yyyyMMdd"
    $attemptOut = Join-Path $LogDirectory "attempt-$stamp.out.tmp"
    $attemptErr = Join-Path $LogDirectory "attempt-$stamp.err.tmp"
    $stdout = Join-Path $LogDirectory "worker-$day.out.log"
    $stderr = Join-Path $LogDirectory "worker-$day.err.log"
    Add-Content -LiteralPath $supervisorLog -Value "$(Get-Date -Format o) starting one-shot worker"
    try {
        $pollArgument = $PollSeconds.ToString([System.Globalization.CultureInfo]::InvariantCulture)
        $workerArguments = '-m youtube_agent.cli --db "' + $DatabasePath.Replace('"', '\\"') + '" --poll-seconds ' + $pollArgument + ' --once worker'
        $process = Start-Process -FilePath $PythonPath -ArgumentList $workerArguments -WorkingDirectory $WorkingDirectory -WindowStyle Hidden -PassThru -Wait -RedirectStandardOutput $attemptOut -RedirectStandardError $attemptErr
        $hadOutput = (Test-Path -LiteralPath $attemptOut) -and (Get-Item -LiteralPath $attemptOut).Length -gt 0
        Add-BoundedLog $attemptOut $stdout
        Add-BoundedLog $attemptErr $stderr
        if ($process.ExitCode -ne 0) {
            Add-Content -LiteralPath $supervisorLog -Value "$(Get-Date -Format o) worker exited code=$($process.ExitCode)"
            Start-Sleep -Seconds $delaySeconds
            $delaySeconds = [Math]::Min(60, $delaySeconds * 2)
        }
        elseif (-not $hadOutput) {
            Start-Sleep -Milliseconds ([int]($PollSeconds * 1000))
            $delaySeconds = 2
        }
        else {
            $delaySeconds = 2
        }
    }
    catch {
        Add-Content -LiteralPath $supervisorLog -Value "$(Get-Date -Format o) worker launch failed type=$($_.Exception.GetType().Name)"
        Start-Sleep -Seconds $delaySeconds
        $delaySeconds = [Math]::Min(60, $delaySeconds * 2)
        Remove-Item -LiteralPath $attemptOut, $attemptErr -Force -ErrorAction SilentlyContinue
    }
}
