# SPDX-License-Identifier: GPL-3.0-or-later
# Update the installed claude-launcher.exe from this repo: pull, build, smoke-test, install.
# Needs git and uv. Settings (%APPDATA%\claude-launcher) and shortcuts are not touched.
param(
    [string]$Destination = (Join-Path $env:LOCALAPPDATA 'Programs\claude-launcher'),
    [switch]$NoPull  # build what is in the folder now
)
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)

if (-not $NoPull) {
    git pull --ff-only
    if ($LASTEXITCODE -ne 0) { throw "git pull failed: nothing was installed" }
}
& .\scripts\build_exe.ps1 | Out-Host  # Out-Host: print its summary before the lines below

New-Item -ItemType Directory -Force $Destination | Out-Null
$exe = Join-Path $Destination 'claude-launcher.exe'
$first = -not (Test-Path $exe)
# Left from earlier updates; one that is still running can't be deleted
Get-ChildItem $Destination -Filter 'claude-launcher-*.old.exe' | Remove-Item -Force -ErrorAction SilentlyContinue
try {
    Copy-Item .\dist\claude-launcher.exe $exe -Force
}
catch [System.IO.IOException] {
    # Windows doesn't overwrite a running exe, but it can be renamed
    $old = "claude-launcher-$(Get-Date -Format yyyyMMddHHmmss).old.exe"
    Rename-Item $exe $old
    try { Copy-Item .\dist\claude-launcher.exe $exe }
    catch { Rename-Item (Join-Path $Destination $old) 'claude-launcher.exe'; throw }
    Write-Host "The launcher is open: restart it to use the new version."
}
Write-Host "Installed $(& $exe --version) in $Destination"
if ($first) { Write-Host "For a desktop shortcut, run: & '$exe' --install" }
