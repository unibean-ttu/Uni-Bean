# Uni-Bean 豆有所應 v1.0｜Windows 首次安裝（請照順序）

**不用先安裝 Ollama、Git、Node.js、SQLite 軟體或 VS Code 擴充套件。**

### 第 1 步：安裝 Python

1. 到 [Python 官方下載頁](https://www.python.org/downloads/windows/) 安裝 Python 3.11 以上版本（已安裝 Python 3.14.3 的電腦可略過）。
2. 若安裝器提供 `Add Python to PATH`，勾選後安裝。
3. 開啟 PowerShell，輸入：

   ```powershell
   py -3 --version
   ```

   預期顯示 `Python 3.x.x`；若找不到，先重新開啟 PowerShell，再確認 Python 安裝。

### 第 2 步：解壓 ZIP（不要在壓縮檔裡直接執行）

解壓縮後建議路徑：

`D:\Uni-Bean 豆有所應`

資料夾內應直接看得到 `啟動_Uni-Bean.cmd` 和 `01_使用者端`，不要多包一層同名資料夾。

### 第 3 步：啟動並安裝 Python 套件

在根目錄雙擊 `啟動_Uni-Bean.cmd`。

首次執行會自動建立 `.venv`、安裝 `12_環境設定/requirements.txt` 內的 5 組 Python 套件：FastAPI、Uvicorn、HTTPX、BeautifulSoup4、pypdf。需有網路。

看到 `Uvicorn running on http://127.0.0.1:8000` 代表可進下一步。視窗保持開啟，關閉後網站就停止。

若希望自己一步一步執行，也可在專案根目錄 PowerShell 輸入：

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r '.\12_環境設定\requirements.txt'
.\.venv\Scripts\python.exe -m uvicorn '02_後端服務.main:app' --host 127.0.0.1 --port 8000
```

### 第 4 步：用瀏覽器檢查

- http://127.0.0.1:8000 （使用者端）
- http://127.0.0.1:8000/api/health （應顯示 `ok: true`、`version: 1.0`）

### 第 5 步：第一次設定管理後臺帳號

開另一個 PowerShell 視窗：

```powershell
cd 'D:\Uni-Bean 豆有所應'
powershell -NoProfile -ExecutionPolicy Bypass -File '.\11_執行與維護工具\set_admin.ps1'
```

依提示設定帳號／至少 12 字元的密碼，之後開啟 http://127.0.0.1:8000/admin 登入。不要把密碼存進 README、GitHub 或專題影片。

### 第 6 步：同步轉系官方資料（Demo 前先測試）

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File '.\11_執行與維護工具\sync_transfer.ps1'
```

此步需要網路連線，而且 PDF 來源有可能變更或無法解析；以輸出的逐份結果為準。網路失敗時只能顯示標記過的歷史來源摘要，不能冒充最新資料。

### 第 7 步：全校校網檢查（選用，可能比較久）

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File '.\11_執行與維護工具\check_sites.ps1'
```

### 第 8 步：備份資料庫（每次展示前建議執行）

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File '.\11_執行與維護工具\backup.ps1'
```

備份會出現在 `10_資料備份`。不要直接刪除 `03_校務資料庫/校網資料.sqlite3`。

### 常見問題

- **出現亂碼、意外的 `}`**：不要複製舊版的 `.ps1`，這版使用 UTF-8 BOM，支援 Windows PowerShell 5.1。
- **8000 port 已被使用**：關掉其他 FastAPI/Uvicorn 視窗再試。
- **開啟首頁但沒有即時公告**：先查看健康檢查及同步報表；校網連線成功才有資料。
- **手機無法連線**：`127.0.0.1` 只代表本機，外網需另外規劃安全公開部署；管理後臺不應直接暴露公網。
