# scripts/start-muse.ps1
# Khởi chạy nhanh Muse Core + Embedded Worker (:8000) và Muse Studio (:5173) trên Windows PowerShell.

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    Write-Error "Không tìm thấy .venv\Scripts\python.exe tại gốc dự án."
}

$ffmpegCmd = Get-Command ffmpeg -ErrorAction SilentlyContinue
if (-not $ffmpegCmd) {
    Write-Warning "Cảnh báo: Chưa tìm thấy 'ffmpeg' trong PATH. Tính năng render MP4 cần cài đặt FFmpeg."
}

Write-Host "==> Đang khởi động Muse Core API + Embedded SQLite Worker tại http://127.0.0.1:8000 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$RepoRoot'; .\.venv\Scripts\python.exe -m uvicorn --app-dir apps/api muse.api.app:create_default_dev_app --factory --host 127.0.0.1 --port 8000"

Write-Host "==> Đang khởi động Giao diện Muse Studio tại http://127.0.0.1:5173 ..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$RepoRoot\apps\web'; npm run dev"

Write-Host "Hoàn tất! Mở trình duyệt tại http://127.0.0.1:5173 để sử dụng Muse Studio." -ForegroundColor Yellow
