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
    (Join-Path $env:USERPROFILE ".local\bin\agy.cmd"),
    (Join-Path $env:APPDATA "npm\agy.cmd"),
    (Join-Path $env:LOCALAPPDATA "Programs\Antigravity\agy.exe"),
    (Join-Path $env:LOCALAPPDATA "Programs\Antigravity\bin\agy.cmd")
)
$AgyPath = if ($AgyCmd) { $AgyCmd.Source } else { $AgyCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1 }
if (-not $AgyPath) {
    Write-Error "Error: official agy binary not found. Install Antigravity CLI first."
    exit 1
}

foreach ($Val in @($RepoDir, $PythonBin)) {
    if ($Val -match '["\x00-\x1f\x7f]') {
        Write-Error "Error: unsafe characters detected in installation path."
        exit 1
    }
}

$BinDir = Join-Path $env:USERPROFILE ".local\bin"
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
$LauncherPath = Join-Path $BinDir "antigravity-quota-reset.cmd"

if ((Test-Path $LauncherPath) -and ((Get-Item $LauncherPath -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
    Write-Error "Error: refusing to overwrite reparse point at $LauncherPath"
    exit 1
}

$SafeRepoSrc = ($RepoDir + "\src").Replace("%", "%%")
$SafePython = $PythonBin.Replace("%", "%%")

$LauncherBody = @"
@echo off
setlocal
set "PYTHONPATH=$SafeRepoSrc"
"$SafePython" -m antigravity_quota_reset %*
"@
Set-Content -Path $LauncherPath -Value $LauncherBody -Encoding ASCII

& $LauncherPath install --cli-path $LauncherPath
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
Write-Host "Installed launcher at $LauncherPath"
