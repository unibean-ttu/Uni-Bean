# Uni-Bean 豆有所應 v1.0｜啟動說明

以下指令都在專案根目錄執行（`啟動_Uni-Bean.cmd` 所在的資料夾）。PowerShell 遇到中文路徑請加引號。

## 一、一般啟動（不使用 AI 模型）

1. 雙擊根目錄的 **`啟動_Uni-Bean.cmd`**。第一次會自動建立 `.venv` 並安裝套件。
2. 看到 `Starting Uni-Bean 1.0...` 後開啟：
   - 使用者端：http://127.0.0.1:8000
   - 管理端：http://127.0.0.1:8000/admin
   - 開發者診斷：http://127.0.0.1:8000/developer（需先登入管理端）
   - 健康檢查：http://127.0.0.1:8000/api/health
3. 停止：在啟動視窗按 `Ctrl + C`。

第一次使用管理端，請另開 PowerShell 設定管理員（密碼至少 12 字元，系統沒有預設密碼）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File '.\11_執行與維護工具\set_admin.ps1'
```

一般啟動時 `UNIBEAN_USE_OLLAMA` 預設為 `0`，回答來自官方資料檢索與整理，不呼叫 AI 模型。

## 二、啟動 Ollama（選用 AI 整理）

### 1. 確認 Ollama 服務已執行

開啟開始功能表的 **Ollama**（工作列右下角會出現 Ollama 圖示），或在 PowerShell 執行：

```powershell
ollama list
```

- 有列出 `qwen2.5:3b`：服務正常，往下一步。
- 出現 `could not connect to a running Ollama instance`：服務沒啟動。請從開始功能表開啟 Ollama，或另開一個 PowerShell 視窗執行 `ollama serve`（這個視窗要保持開著）。
- 沒有 `qwen2.5:3b`：執行 `ollama pull qwen2.5:3b`（約 1.9 GB）。

也可以直接檢查 API：

```powershell
Invoke-RestMethod 'http://127.0.0.1:11434/api/tags'
```

**建議先預載模型**（Uni-Bean 等模型最多 45 秒，沒預載的話第一題可能直接改用官方檢索答案）：

```powershell
ollama run qwen2.5:3b "你好" --keepalive 30m
```

看到模型回覆後即完成載入；`--keepalive 30m` 讓模型閒置 30 分鐘內保持載入，適合報告或 Demo 前執行。

### 2. 以「啟用 Ollama」模式啟動 Uni-Bean

在專案根目錄開一個 **新的** PowerShell 視窗：

```powershell
$env:UNIBEAN_USE_OLLAMA = '1'
$env:UNIBEAN_OLLAMA_MODEL = 'qwen2.5:3b'
.\.venv\Scripts\python.exe -m uvicorn '02_後端服務.main:app' --host 127.0.0.1 --port 8000
```

- 這兩個環境變數只在這個視窗有效，關掉視窗就恢復為不使用模型。
- 不要用雙擊 `啟動_Uni-Bean.cmd`，那個方式不會帶入上面兩個設定。

### 3. 確認模型真的接上

1. 登入管理端後開啟 http://127.0.0.1:8000/developer 。上方「本機模型（Ollama）」應顯示 **啟用**；下方「本機模型與測試」表格應為 `UNIBEAN_USE_OLLAMA`＝1（啟用）、Ollama 服務＝可連線、模型已安裝＝已安裝。
2. 在使用者端提問。經過模型的回答會標示 **「AI 整理・附來源」**，並附「AI 草稿、未逐句人工核實」提醒。

### 什麼題目會用到模型

只有同時符合以下條件才會呼叫模型，其他題目照常走官方指引或規則：

- 檢索到含正文的官方文件；
- 不是規章、學年度、申請資格、費用期限、學分等需要精確規定的題目；
- 模型回答通過把關：說「無法確認／與問題無關」，或寫出來源沒有的數字時，不採用，改回官方檢索回答。

因此大多數題目不會經過模型，這是設計如此。資料庫正文越多（先做校網同步），可交給模型整理的題目才會增加。

### 速度

- 本機使用 NVIDIA RTX 2070 GPU（實測 100% GPU）。載入時間：剛開機第一次可能需數分鐘（2026-12-08 實測約 4 分鐘），之後重新載入約 10 秒；載入後每題約 2 秒。
- Uni-Bean 等模型最多 45 秒；超過就放棄模型結果，直接回覆官方檢索答案，不會卡住。所以請先依「二之 1」預載。
- 預設閒置 5 分鐘後模型會卸載（用 `--keepalive 30m` 預載可延長），卸載後再次使用要重新載入。

## 三、常見問題

| 狀況 | 處理方式 |
|---|---|
| `ollama serve` 出現 `mkdir D:\Uni-Bean: The system cannot find the path specified` | 使用者環境變數 `OLLAMA_MODELS` 指到不存在的 D 槽。已於 2026-12-08 改為 `C:\Users\karen\.ollama\models`；若又出現，請到「系統內容 → 環境變數」修正後，**重新開啟** PowerShell。 |
| `address already in use`（11434） | Ollama 已在背景執行，不需要再啟動一次，直接用 `ollama list` 確認。 |
| 開發者診斷顯示「未啟用」 | 啟動 FastAPI 的視窗沒有設定 `UNIBEAN_USE_OLLAMA=1`，請依「二之 2」重新啟動。 |
| 回答都沒有「AI 整理」標籤 | 多數情況是正常的：只有符合條件的題目才會經過模型。若剛開機，也可能是模型還在載入而超過 45 秒，請先預載。 |
| 8000 埠被占用 | 先關掉其他 Uni-Bean 視窗，或執行 `Get-NetTCPConnection -LocalPort 8000` 找出占用的程式。 |

## 四、停止

1. Uni-Bean：在 FastAPI 視窗按 `Ctrl + C`。
2. Ollama：在工作列右下角 Ollama 圖示按右鍵 →「Quit Ollama」；若是用 `ollama serve` 開的，就在那個視窗按 `Ctrl + C`。

更多說明：`README_從這裡開始.md`、`07_操作說明/驗收紀錄_20261208_接手修正.md`（第 5 節 Ollama 實測）。
