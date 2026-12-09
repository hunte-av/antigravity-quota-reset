$ErrorActionPreference = "Stop"

$RepoDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BinDir = Join-Path $env:USERPROFILE ".local\bin"
$LauncherPath = Join-Path $BinDir "antigravity-quota-reset.cmd"

if (Test-Path $LauncherPath) {
    & $LauncherPath uninstall @args
    Remove-Item -Force $LauncherPath
    Write-Host "Removed launcher at $LauncherPath"
} else {
    $PythonCmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PythonCmd) {
        $PythonCmd = Get-Command python3 -ErrorAction SilentlyContinue
    }
    if (-not $PythonCmd) {
        Write-Error "Error: neither launcher nor python found."
        exit 1
    }
    $env:PYTHONPATH = Join-Path $RepoDir "src"
    & $PythonCmd.Source -m antigravity_quota_reset uninstall @args
}
