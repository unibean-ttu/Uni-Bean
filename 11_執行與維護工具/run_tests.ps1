$ErrorActionPreference='Stop'
# 執行全部自動化測試，並輸出 JUnit 報告供「開發者診斷」頁讀取。
# 測試一律使用暫存資料庫複本（06_測試驗證/conftest.py），不會寫入正式資料庫。
$root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $root
$python=Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run Uni-Bean startup first.' }
& $python -m pip install -q -r (Join-Path $root '12_環境設定\requirements-dev.txt')
$report=Join-Path $root '06_測試驗證\最近測試結果.xml'
& $python -m pytest -q (Join-Path $root '06_測試驗證') "--junitxml=$report"
$code=$LASTEXITCODE
Write-Host ''
Write-Host "測試報告：$report"
if ($code -ne 0) { Write-Host '有測試失敗，請查看上方輸出。' -ForegroundColor Red; exit $code }
Write-Host '全部測試通過。' -ForegroundColor Green
