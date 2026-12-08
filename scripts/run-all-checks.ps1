# scripts/run-all-checks.ps1
# Chạy toàn bộ kiểm thử tự động Backend (pytest), Giao diện (Vitest) và Build Production (TypeScript + Vite).

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

Write-Host "[1/3] Chạy bộ kiểm thử Backend, Worker, Media FFmpeg & E2E (pytest)..." -ForegroundColor Cyan
.\.venv\Scripts\python.exe -m pytest -v
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[2/3] Chạy bộ kiểm thử Giao diện Muse Studio (Vitest)..." -ForegroundColor Cyan
Push-Location "$RepoRoot\apps\web"
try {
    npm run test
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

    Write-Host "[3/3] Kiểm tra kiểu TypeScript nghiêm ngặt & Build Vite Production..." -ForegroundColor Cyan
    npm run build
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}

Write-Host "Tất cả kiểm tra SPEC_00..13 đều XANH!" -ForegroundColor Green
