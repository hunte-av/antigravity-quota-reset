$ErrorActionPreference = "Stop"

$RepoDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $PythonCmd) {
    $PythonCmd = Get-Command python3 -ErrorAction SilentlyContinue
}
if (-not $PythonCmd) {
    Write-Error "Error: python (Python 3.9+) is required but not found."
    exit 1
}
$PythonBin = $PythonCmd.Source

$AgyCmd = Get-Command agy -ErrorAction SilentlyContinue
$AgyCandidates = @(
    (Join-Path $env:USERPROFILE ".local\bin\agy.exe"),
    (Join-Path $env:LOCALAPPDATA "Programs\Antigravity\agy.exe")
)
$AgyPath = if ($AgyCmd) { $AgyCmd.Source } else { $AgyCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1 }
if (-not $AgyPath) {
    Write-Error "Error: official agy binary not found. Install Antigravity CLI first."
    exit 1
}

$BinDir = Join-Path $env:USERPROFILE ".local\bin"
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
$LauncherPath = Join-Path $BinDir "antigravity-quota-reset.cmd"

$LauncherBody = @"
@echo off
setlocal
set "PYTHONPATH=$RepoDir\src"
"$PythonBin" -m antigravity_quota_reset %*
"@
Set-Content -Path $LauncherPath -Value $LauncherBody -Encoding ASCII

& $LauncherPath install --cli-path $LauncherPath
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
Write-Host "Installed launcher at $LauncherPath"
