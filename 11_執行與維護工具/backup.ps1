$ErrorActionPreference='Stop'
$root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $root
$python=Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run Uni-Bean startup first.' }
& $python (Join-Path $PSScriptRoot 'backup_database.py')
if ($LASTEXITCODE -ne 0) { throw 'Backup failed.' }
