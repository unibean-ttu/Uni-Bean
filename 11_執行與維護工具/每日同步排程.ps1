<#
Uni-Bean v1.0 校網自動同步排程（Windows 工作排程器，PowerShell 5.1 相容）

用法（從任何路徑執行皆可）：
  每天一次：powershell -NoProfile -ExecutionPolicy Bypass -File '.\11_執行與維護工具\每日同步排程.ps1' -Action Register [-Time 06:30]
  每小時一次：powershell -NoProfile -ExecutionPolicy Bypass -File '.\11_執行與維護工具\每日同步排程.ps1' -Action Register -Every Hourly [-Hours 1]
  調整數量：再加 -Rounds 2 -DetailLimit 60 -PdfLimit 10（每次跑 2 輪；每輪最多補 60 篇內文、10 份 PDF）
  狀態：powershell -NoProfile -ExecutionPolicy Bypass -File '.\11_執行與維護工具\每日同步排程.ps1' -Action Status
  立即執行一次：... -Action Run
  取消註冊：... -Action Unregister

每次執行：先備份 SQLite（backup_database.py）→ 備份成功才同步（定期同步校網.py --once --rounds N）
→ 紀錄寫入 10_資料備份\同步紀錄\。只存取官方白名單網站，每輪最多補抓 28 篇內文。
每小時模式：每次只同步 1 輪；資料庫備份 24 小時內最多做一次（避免每小時多一份約 5 MB 的備份）。
重新以不同模式 Register 會覆蓋原本的排程（同一個排程名稱）。
注意：同步會寫入 UNIBEAN_DB 指定的資料庫（未設定時為正式資料庫 03_校務資料庫\校網資料.sqlite3）。
#>
param(
    [ValidateSet('Register', 'Unregister', 'Status', 'Run')]
    [string]$Action = 'Status',
    [ValidateSet('Daily', 'Hourly')]
    [string]$Every = 'Daily',
    [string]$Time = '06:30',
    [ValidateRange(1, 12)]
    [int]$Hours = 1,
    [ValidateRange(1, 10)]
    [int]$Rounds = 0,
    [ValidateRange(7, 365)]
    [int]$KeepDays = 30,
    # 每輪最多補抓幾篇公告內文（1–120）與幾份 PDF 附件（0–30）
    [ValidateRange(1, 120)]
    [int]$DetailLimit = 28,
    [ValidateRange(0, 30)]
    [int]$PdfLimit = 8
)
$ErrorActionPreference = 'Stop'
$TaskName = 'Uni-Bean 校網自動同步'
$OldTaskName = 'Uni-Bean 每日校網同步'
# 未指定輪數：每天模式 2 輪（補較多內文）；每小時模式 1 輪（每次請求量較小）。
if ($Rounds -eq 0) { $Rounds = $(if ($Every -eq 'Hourly') { 1 } else { 2 }) }
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $root
$python = Join-Path $root '.venv\Scripts\python.exe'
$logDir = Join-Path $root '10_資料備份\同步紀錄'

function Invoke-DailySync {
    if (-not (Test-Path -LiteralPath $python)) { throw '找不到 .venv，請先執行 啟動_Uni-Bean.cmd 建立環境。' }
    New-Item -ItemType Directory -Force -Path $logDir | Out-Null
    $log = Join-Path $logDir ('同步_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '.log')
    $env:PYTHONIOENCODING = 'utf-8'
    $ok = $true
    "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] Uni-Bean v1.0 校網同步開始（$Every）" | Out-File -LiteralPath $log -Encoding utf8
    $backupDir = Join-Path $root '10_資料備份'
    $recent = Get-ChildItem -LiteralPath $backupDir -Filter '校務資料庫備份_*.sqlite3' -ErrorAction SilentlyContinue |
        Where-Object { $_.LastWriteTime -gt (Get-Date).AddHours(-24) } | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    $exitCode = 0
    if ($Every -eq 'Hourly' -and $recent -and -not $env:UNIBEAN_DB) {
        "24 小時內已有資料庫備份（$($recent.Name)），本次略過備份。" | Out-File -LiteralPath $log -Encoding utf8 -Append
    }
    else {
        & $python (Join-Path $PSScriptRoot 'backup_database.py') 2>&1 | ForEach-Object { "$_" } | Out-File -LiteralPath $log -Encoding utf8 -Append
        $exitCode = $LASTEXITCODE
    }
    if ($exitCode -ne 0) {
        '備份失敗，本次不同步。' | Out-File -LiteralPath $log -Encoding utf8 -Append
        $ok = $false
    }
    else {
        & $python (Join-Path $PSScriptRoot '定期同步校網.py') --once --rounds $Rounds --detail-limit $DetailLimit --pdf-limit $PdfLimit 2>&1 | ForEach-Object { "$_" } | Out-File -LiteralPath $log -Encoding utf8 -Append
        if ($LASTEXITCODE -ne 0) { $ok = $false }
    }
    # 只清理本排程自己的舊紀錄檔；資料庫備份不自動刪除（避免誤刪手動備份）。
    Get-ChildItem -LiteralPath $logDir -Filter '同步_*.log' | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-$KeepDays) } | Remove-Item -Force -Confirm:$false
    "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] 結束：" + ($(if ($ok) { '成功' } else { '有錯誤' })) | Out-File -LiteralPath $log -Encoding utf8 -Append
    Get-Content -LiteralPath $log -Encoding UTF8
    Write-Host "紀錄檔：$log"
    if (-not $ok) { exit 1 }
}

switch ($Action) {
    'Run' { Invoke-DailySync }
    'Register' {
        $at = [datetime]::ParseExact($Time, 'HH:mm', $null)
        $script = Join-Path $PSScriptRoot '每日同步排程.ps1'
        $arg = '-NoProfile -ExecutionPolicy Bypass -File "' + $script + '" -Action Run -Rounds ' + $Rounds + ' -KeepDays ' + $KeepDays + ' -DetailLimit ' + $DetailLimit + ' -PdfLimit ' + $PdfLimit
        if ($Every -eq 'Hourly') {
            $arg += ' -Every Hourly'
            # 從下一個整點開始，每 $Hours 小時重複一次（不設結束時間）。
            $start = (Get-Date).Date.AddHours((Get-Date).Hour + 1)
            $trigger = New-ScheduledTaskTrigger -Once -At $start -RepetitionInterval (New-TimeSpan -Hours $Hours)
            $limit = New-TimeSpan -Minutes 50
            $when = "從 $($start.ToString('HH:mm')) 起每 $Hours 小時"
        }
        else {
            $trigger = New-ScheduledTaskTrigger -Daily -At $at
            $limit = New-TimeSpan -Hours 1
            $when = "每天 $Time"
        }
        $taskAction = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $arg -WorkingDirectory $root
        # 電腦當時關機或睡眠：開機後補跑；上一輪還沒結束就略過這一輪；使用電池也執行。
        $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit $limit -MultipleInstances IgnoreNew
        if (Get-ScheduledTask -TaskName $OldTaskName -ErrorAction SilentlyContinue) { Unregister-ScheduledTask -TaskName $OldTaskName -Confirm:$false }
        Register-ScheduledTask -TaskName $TaskName -Action $taskAction -Trigger $trigger -Settings $settings -Description 'Uni-Bean v1.0：備份資料庫後同步大同大學官方公開網站公告' -Force | Out-Null
        Write-Host "已註冊排程「$TaskName」：$when 執行（僅在目前使用者登入時執行）。" -ForegroundColor Green
        Write-Host "每次 $Rounds 輪；每輪最多補抓 $DetailLimit 篇內文、$PdfLimit 份 PDF。"
        Write-Host '查看狀態：-Action Status；取消：-Action Unregister'
    }
    'Unregister' {
        $removed = $false
        foreach ($name in @($TaskName, $OldTaskName)) {
            if (Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue) {
                Unregister-ScheduledTask -TaskName $name -Confirm:$false
                Write-Host "已取消排程「$name」。"; $removed = $true
            }
        }
        if (-not $removed) { Write-Host '尚未註冊排程，無需取消。' }
    }
    'Status' {
        $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        if (-not $task) { Write-Host "尚未註冊排程「$TaskName」。註冊請加 -Action Register。" }
        else {
            $info = Get-ScheduledTaskInfo -TaskName $TaskName
            Write-Host "排程：$TaskName（狀態 $($task.State)）"
            Write-Host "上次執行：$($info.LastRunTime)　結果碼：$($info.LastTaskResult)　下次執行：$($info.NextRunTime)"
        }
        $last = Get-ChildItem -LiteralPath $logDir -Filter '同步_*.log' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if ($last) { Write-Host "最近紀錄：$($last.FullName)"; Get-Content -LiteralPath $last.FullName -Encoding UTF8 -Tail 6 }
    }
}
