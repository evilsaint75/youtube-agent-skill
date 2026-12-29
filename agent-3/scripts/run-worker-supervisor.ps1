[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$PythonPath,
    [Parameter(Mandatory = $true)][string]$DatabasePath,
    [string]$LogDirectory = "$env:LOCALAPPDATA\YouTubeAgent3\logs",
    [ValidateRange(0.1, 60)][double]$PollSeconds = 2
)

$ErrorActionPreference = "Stop"
$PythonPath = [System.IO.Path]::GetFullPath($PythonPath)
$DatabasePath = [System.IO.Path]::GetFullPath($DatabasePath)
$LogDirectory = [System.IO.Path]::GetFullPath($LogDirectory)

if (-not (Test-Path -LiteralPath $PythonPath -PathType Leaf)) {
    throw "Python executable not found: $PythonPath"
}
New-Item -ItemType Directory -Force -Path $LogDirectory | Out-Null
$supervisorLog = Join-Path $LogDirectory "supervisor.log"
$delaySeconds = 2

while ($true) {
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $stdout = Join-Path $LogDirectory "worker-$stamp.out.log"
    $stderr = Join-Path $LogDirectory "worker-$stamp.err.log"
    Add-Content -LiteralPath $supervisorLog -Value "$(Get-Date -Format o) starting worker"
    try {
        $process = Start-Process -FilePath $PythonPath -ArgumentList @(
            "-m", "youtube_agent.cli", "--db", $DatabasePath,
            "--poll-seconds", "$PollSeconds", "worker"
        ) -NoNewWindow -PassThru -Wait -RedirectStandardOutput $stdout -RedirectStandardError $stderr
        Add-Content -LiteralPath $supervisorLog -Value "$(Get-Date -Format o) worker exited code=$($process.ExitCode)"
    }
    catch {
        Add-Content -LiteralPath $supervisorLog -Value "$(Get-Date -Format o) worker launch failed type=$($_.Exception.GetType().Name)"
    }
    Start-Sleep -Seconds $delaySeconds
    $delaySeconds = [Math]::Min(60, $delaySeconds * 2)
}
