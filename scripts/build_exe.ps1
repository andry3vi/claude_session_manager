# SPDX-License-Identifier: GPL-3.0-or-later
# Build dist\claude-launcher.exe (one file, no Python needed to run it) and smoke-test it.
$ErrorActionPreference = 'Stop'
Set-Location (Split-Path $PSScriptRoot -Parent)

uv sync --frozen --group build
uv run --frozen pyinstaller --noconfirm --clean --onefile --console `
    --name claude-launcher `
    --collect-all textual --collect-all rich `
    --distpath dist --workpath build --specpath build `
    packaging\entry.py
if ($LASTEXITCODE -ne 0) { throw "pyinstaller failed" }

# Smoke test with an empty data folder, so the build never touches real settings
$env:CLAUDE_LAUNCHER_HOME = Join-Path ([IO.Path]::GetTempPath()) "claude-launcher-smoke-$PID"
try {
    & .\dist\claude-launcher.exe --version
    & .\dist\claude-launcher.exe --selftest
    if ($LASTEXITCODE -ne 0) { throw "selftest failed" }
}
finally {
    Remove-Item -Recurse -Force $env:CLAUDE_LAUNCHER_HOME -ErrorAction SilentlyContinue
    Remove-Item Env:\CLAUDE_LAUNCHER_HOME
}
Get-Item .\dist\claude-launcher.exe | Select-Object Name, @{ n = 'MB'; e = { [math]::Round($_.Length / 1MB, 1) } }
