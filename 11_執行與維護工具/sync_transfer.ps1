$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $root
$python=Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run Uni-Bean startup first.' }
$dir=Get-ChildItem -LiteralPath $root -Directory | Where-Object { $_.Name -like '04_*' } | Select-Object -First 1
$script=Get-ChildItem -LiteralPath $dir.FullName -Filter '*.py' | Where-Object { $_.Name -like '*轉系*' } | Select-Object -First 1
if (-not $script) { throw 'Transfer-sync Python script not found.' }
& $python $script.FullName
if ($LASTEXITCODE -ne 0) { throw 'Transfer-sync failed.' }
