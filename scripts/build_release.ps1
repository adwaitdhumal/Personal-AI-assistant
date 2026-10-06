# PowerShell script to build the Personal AI Desktop Assistant release distribution

$ErrorActionPreference = "Stop"

Write-Host "==================================================" -ForegroundColor Cyan
Write-Host " Building Personal AI Desktop Assistant (M11)    " -ForegroundColor Cyan
Write-Host "==================================================" -ForegroundColor Cyan

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Error "Virtual environment python not found at $VenvPython"
    exit 1
}

# 1. Clean previous builds
Write-Host "`n[1/3] Cleaning previous build artifacts..." -ForegroundColor Yellow
if (Test-Path "dist\PersonalAI") {
    Remove-Item -Recurse -Force "dist\PersonalAI"
}
if (Test-Path "build\PersonalAI") {
    Remove-Item -Recurse -Force "build\PersonalAI"
}

# 2. Run PyInstaller
Write-Host "`n[2/3] Compiling application bundle with PyInstaller..." -ForegroundColor Yellow
& $VenvPython -m PyInstaller --clean --noconfirm packaging/PersonalAI.spec

if ($LASTEXITCODE -ne 0) {
    Write-Error "PyInstaller compilation failed with exit code $LASTEXITCODE"
    exit $LASTEXITCODE
}

# 3. Verify Artifact
$ExePath = "dist\PersonalAI\PersonalAI.exe"
if (-not (Test-Path $ExePath)) {
    Write-Error "Executable not found at $ExePath"
    exit 1
}

$DistSize = (Get-ChildItem -Recurse "dist\PersonalAI" | Measure-Object -Property Length -Sum).Sum / 1MB
Write-Host "`n[3/3] Build completed successfully!" -ForegroundColor Green
Write-Host "Output: $ExePath" -ForegroundColor Green
Write-Host ("Total bundle size: {0:N2} MB" -f $DistSize) -ForegroundColor Green
Write-Host "==================================================" -ForegroundColor Cyan
