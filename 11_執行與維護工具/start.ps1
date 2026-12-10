# Uni-Bean 1.0. Compatible with Windows PowerShell 5.1 and PowerShell 7.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $root
$venvPython = Join-Path $root '.venv\Scripts\python.exe'
$req = Join-Path $root '12_環境設定\requirements.txt'
# Find Chinese settings folder by its fixed numeric prefix, without depending on console encoding.
$cfg = Get-ChildItem -LiteralPath $root -Directory | Where-Object { $_.Name -like '12_*' } | Select-Object -First 1
if (-not $cfg) { throw 'Configuration folder 12_* not found' }
$req = Join-Path $cfg.FullName 'requirements.txt'
if (-not (Test-Path -LiteralPath $venvPython)) {
    Write-Host '[1/3] Creating virtual environment...' -ForegroundColor Cyan
    if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 -m venv (Join-Path $root '.venv') }
    elseif (Get-Command python -ErrorAction SilentlyContinue) { & python -m venv (Join-Path $root '.venv') }
    else { throw 'Python 3.11 or newer not found. Install Python first.' }
    if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed.' }
}
if (-not (Test-Path -LiteralPath $venvPython)) { throw 'Python executable missing in .venv' }
Write-Host '[2/3] Checking Python dependencies...' -ForegroundColor Cyan
& $venvPython -c 'import fastapi,uvicorn,httpx,bs4,pypdf'
if ($LASTEXITCODE -ne 0) {
    & $venvPython -m pip install -r $req
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Check pip output.' }
}
# Optional local LLM (Ollama): turn on only when the service and model are really available.
# To force it off: set UNIBEAN_USE_OLLAMA=0 before starting.
if (-not $env:UNIBEAN_USE_OLLAMA) {
    $model = if ($env:UNIBEAN_OLLAMA_MODEL) { $env:UNIBEAN_OLLAMA_MODEL } else { 'qwen2.5:3b' }
    try {
        $tags = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 3
        if ($tags.models | Where-Object { $_.name -eq $model }) {
            $env:UNIBEAN_USE_OLLAMA = '1'; $env:UNIBEAN_OLLAMA_MODEL = $model
            Write-Host "Ollama: ON ($model)" -ForegroundColor Green
        } else { Write-Host "Ollama: OFF (model $model not found; run: ollama pull $model)" -ForegroundColor Gray }
    } catch { Write-Host 'Ollama: OFF (Ollama service is not running)' -ForegroundColor Gray }
}
Write-Host '[3/3] Starting Uni-Bean 1.0...' -ForegroundColor Green
Write-Host 'Home:  http://127.0.0.1:8000' -ForegroundColor Yellow
Write-Host 'Admin: http://127.0.0.1:8000/admin' -ForegroundColor Yellow
Write-Host 'Stop server with Ctrl+C.' -ForegroundColor Gray
& $venvPython -m uvicorn "02_後端服務.main:app" --host 127.0.0.1 --port 8000
if ($LASTEXITCODE -ne 0) { throw 'FastAPI failed. Is port 8000 in use?' }
