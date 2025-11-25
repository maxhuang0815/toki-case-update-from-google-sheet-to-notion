# 攝影案同步腳本

自動從公司 Google Sheet 篩選「主攝 = Max」的案子，依照合約編號同步到個人 Notion 資料庫。

## 需求
- 欄位假設  
  - Google Sheet：`主攝`、`合約編號`。  
  - Notion 資料庫：`合約`（建議設定為 **Title** 欄位，內容是合約編號，作為唯一鍵）。
- Python 3.x。

## 檔案
- `sync.py`：同步腳本。
- `requirements.txt`：所需套件。
- `.env`：放 token 與設定（自行建立）。
- `credentials.json`：Google OAuth 憑證（放在本資料夾，自己下載）。
- `token.json`：首次授權後自動產生，包含 Google refresh token。

## 安裝套件
```bash
pip install -r requirements.txt
```

## 需要的設定
在本資料夾建立 `.env`：
```
NOTION_TOKEN=你的 Notion 整合 token
NOTION_DATABASE_ID=你的資料庫 ID
PHOTOGRAPHER_NAME=Max                # 若要改成其他名字可調整
NOTION_CONTRACT_PROPERTY=合約        # Notion 欄位名稱，預設合約
GOOGLE_SHEETS_SPREADSHEET_ID=1Ky18_KlXYgDSADmsQzprlFTJ4UOb78_EJ2RtRoWTHwg
```

## 取得 Notion 資料庫 ID
1) 在 Notion 右上角「Share」> 複製連結。  
2) 連結格式類似 `https://www.notion.so/workspace/xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx?v=...`。  
3) `xxxxxxxx...` 這串 32/36 字元就是資料庫 ID，貼到 `NOTION_DATABASE_ID`。  
4) 在 Notion 建立一個文字/Title 欄位命名為「合約」，並讓它當資料庫的 Title 欄位。

## 取得 Notion 整合 token
1) 前往 https://www.notion.so/my-integrations 建立新整合。  
2) 記下 Internal Integration Token，貼到 `NOTION_TOKEN`。  
3) 回到資料庫頁面，點「Share」> 邀請該整合，給予編輯權限。

## 準備 Google OAuth 憑證 (用個人帳號)
1) 前往 https://console.cloud.google.com/ 建立/選擇專案。  
2) 啟用 API：左側「APIs & Services」>「Library」，搜尋並啟用 **Google Sheets API**。  
3) 建立 OAuth 同意畫面（External），並發布。  
4) 建立憑證：`Create Credentials` > `OAuth client ID` > `Desktop app`。  
5) 下載 `credentials.json` 放到本資料夾。  
6) 首次跑腳本時會跳出瀏覽器登入並授權，完成後會產生 `token.json`。

## 執行
```bash
python sync.py
```
輸出會顯示「新增」或「更新」的合約編號。

## 排程（cron 範例）
```cron
*/30 * * * * cd /Users/maxhuang/Documents/攝影案子同步腳本 && /usr/bin/python3 sync.py >> cron.log 2>&1
```
記得確認 Python 路徑是否為 `/usr/bin/python3`，並確保 `.env`、`credentials.json` 在同一資料夾。

## 服務帳號 vs 個人 OAuth
- **個人帳號 OAuth**（本腳本預設）：你在瀏覽器登入授權，取得 `token.json`，之後可自動刷新。  
- **服務帳號**：給機器用的帳號（沒有 UI 登入），需在 Google Cloud 建立 Service Account，下載 JSON 並將 Sheet 分享給該帳號。若未來想免手動登入可改用此方式。

## 目前同步範圍
- 篩選條件：`主攝` 包含 Max（不分大小寫）。
- 唯一鍵：`合約編號`。  
- 寫入 Notion：`合約` 欄位（Title），若已有相同合約編號則更新該頁，否則新增。

若 Google Sheet 或 Notion 欄位名稱不同，請在 `.env` 調整對應變數後再執行。 

## 日期過濾（只同步執行當天含以後）
- 預設會讀取 `婚期` 欄位的日期，僅處理「執行日（含）」之後的案子。  
- `.env` 可設定：
  - `DATE_COLUMN`：日期欄位名稱（預設 `婚期`）。  
  - `TIMEZONE`：時區（預設 `Asia/Taipei`）。  
- 如果日期欄位沒有值，程式會嘗試從合約編號裡的 8 碼日期（如 20250524）推斷；推斷不到則跳過。 

## 認證與分享給他人
- 與你相關/需保密的檔案與變數：
  - `.env` 內的 `NOTION_TOKEN`（你的 Notion 整合 Token）、`NOTION_DATABASE_ID`。
  - `credentials.json`（你的 Google OAuth client id/secret）。
  - `token.json`（你授權後的 refresh token，允許讀取 Google Sheet）。
- 若要給其他人用：
  1) 不要分享上述敏感檔案；只分享程式碼、`requirements.txt`、`.env.example`、`run.sh`。  
  2) 他們自行建立 Notion 整合、取得自己的 `NOTION_TOKEN`、自己的資料庫 ID，填入 `.env`。  
  3) 他們自行在 Google Cloud 建立 OAuth 用戶端並下載自己的 `credentials.json`，放進資料夾。  
  4) 首次 `python sync.py` 會跑瀏覽器授權，產生他們自己的 `token.json`。  
  5) 確保他們的 Notion 整合已被邀請到對應資料庫，Google 帳號有該 Sheet 的讀取權限。
