param(
    [switch]$SkipFrontend
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"

function Test-Command($Name) {
    return $null -ne (Get-Command $Name -ErrorAction SilentlyContinue)
}

function Invoke-Uv {
    param([string[]]$Arguments)
    if (Test-Command "uv") {
        & uv @Arguments
    } else {
        & python -m uv @Arguments
    }
}

Write-Host "==> Checking runtime tools"
python --version
node --version
corepack --version

if (-not (Test-Command "uv")) {
    Write-Host "==> uv not found, installing uv with pip"
    python -m pip install --user uv
}

Write-Host "==> Preparing local config files"
if ((Test-Path (Join-Path $Root ".env.example")) -and -not (Test-Path (Join-Path $Root ".env"))) {
    Copy-Item (Join-Path $Root ".env.example") (Join-Path $Root ".env")
}
if ((Test-Path (Join-Path $Root "config.example.yaml")) -and -not (Test-Path (Join-Path $Root "config.yaml"))) {
    Copy-Item (Join-Path $Root "config.example.yaml") (Join-Path $Root "config.yaml")
}
if ((Test-Path (Join-Path $Frontend ".env.example")) -and -not (Test-Path (Join-Path $Frontend ".env"))) {
    Copy-Item (Join-Path $Frontend ".env.example") (Join-Path $Frontend ".env")
}

Write-Host "==> Installing backend dependencies with uv"
Push-Location $Backend
Invoke-Uv -Arguments @("sync", "--frozen")
Pop-Location

if (-not $SkipFrontend) {
    Write-Host "==> Installing frontend dependencies with pnpm"
    Push-Location $Frontend
    corepack pnpm install --frozen-lockfile
    Pop-Location
}

if (-not (Test-Command "ffmpeg")) {
    Write-Warning "ffmpeg was not found in PATH. Video merge/edit helper features may be unavailable."
}

Write-Host ""
Write-Host "Setup complete. Fill .env and config.yaml, then start backend and frontend:"
Write-Host "  cd backend"
Write-Host "  .\.venv\Scripts\python.exe -m uvicorn app.gateway.app:app --host 0.0.0.0 --port 8001 --reload"
Write-Host "  cd ..\frontend"
Write-Host "  corepack pnpm dev"


