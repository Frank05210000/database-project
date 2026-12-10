# 交接說明：期末簡報與 Demo 影片是怎麼做的

這份文件給接手的組員：說明期末 Demo 的兩樣繳交物（簡報、影片）從哪裡來、改了內容要怎麼重新產生。
整個 repo 的檔案索引見 [INDEX.md](../INDEX.md)，網站本身的架構與安裝見 [README.md](../README.md)。

## 一、先把環境準備好

| 需要的東西 | 用途 | 安裝方式（macOS） |
|---|---|---|
| Docker Desktop | 跑 PostgreSQL、後端、前端 | 官網下載 |
| tectonic | 把 ER、schema、FD 圖從 LaTeX 轉成簡報用的圖 | `brew install tectonic` |
| Python 3 + `playwright`、`Pillow` | 錄影、截圖 | `pip install playwright pillow`（用本機 Google Chrome，不用另外下載瀏覽器） |
| Google Chrome | Playwright 錄影用的瀏覽器 | 官網下載 |
| ffmpeg | 剪輯影片 | `brew install ffmpeg` |
| Noto Sans TC Medium | 影片字幕字型，放在 `~/Library/Fonts/NotoSansTC-Medium.ttf` | Google Fonts 下載 |

啟動網站（簡報的查詢截圖和影片都需要網站在跑）：

```bash
./start.sh
```

需要乾淨的示範資料時（例如重錄影片前），用這個清空資料庫重新載入：

```bash
./start.sh reset
```

網址：前端 <http://localhost:5173>，後端 API 文件 <http://localhost:8001/docs>，PostgreSQL 在 `localhost:5433`（帳密 `fuwa` / `fuwa`）。
示範帳號：`admin/admin123`、`staff/staff123`、`manager/staff123`、`alice/customer123`。

## 二、期末簡報（`final/slides/`）

成品：[export/FUWA_FUWA_Final.pdf](slides/export/FUWA_FUWA_Final.pdf)、[.pptx](slides/export/FUWA_FUWA_Final.pptx)，以及可直接用瀏覽器開的 [index.html](slides/index.html)（← → 換頁、F 全螢幕，第 12 頁內嵌 Demo 影片）。

### 怎麼來的

- 風格完全沿用**期中簡報**（[slides/index.html](../slides/index.html)）：同一份 `base.css`、條紋遮陽棚、吉祥物插圖；每頁一行英文＋中文的 kicker、一句中文主張＋英文副標、卡片重點、頁尾標資料來源與頁碼。
- 頁面依課程 Final Demo 要求排列，共 13 頁（頁面與要求的對照見 [outline.md](slides/outline.md)）：
  封面 → 期中以來改了什麼 → 修訂後的 user stories → 修訂後的系統架構 → 修訂後的 ER model → 修訂後的 schema → 函數相依與正規化 → 資料庫如何守規則 → 檢視表 V1/V2 → 複雜查詢 Q1–Q4 → 生成式 AI 的使用 → Demo 影片與 Live Demo → 結論與 Thank you
- 頁面上的數字（16 張表、31 個 CHECK、21 個 FK、32 個 trigger、10 個索引、BCNF 分析）都是從 `db/init/*.sql` 和資料庫的系統表實際算出來的，內容以 Phase 4 報告為準。
- 每頁講稿在 `notes.json`，匯出 PPTX 時會寫進備忘稿。

### 改內容後重新產生

先 `./start.sh reset` 讓資料庫是乾淨的示範資料，再依需要執行：

```bash
python3 final/slides/tools/make_figs.py
```

```bash
python3 final/slides/tools/schema_data.py
```

```bash
python3 final/slides/tools/query_shots.py --container project-db-1
```

```bash
python3 final/slides/tools/export.py
```

依序是：ER、schema、FD 圖（從 `phase4/` 的 LaTeX 轉成圖片）；第 6 頁的資料表（讀 `db/init/01_schema.sql`）；第 9、10 頁的查詢結果截圖（在 `BEGIN … ROLLBACK` 裡執行，不改資料）；最後匯出 PNG、PDF、PPTX 到 `export/`。

- PPTX 每頁是整張圖片，不能直接改字；要改內容請改 `index.html` 再匯出。
- 頁面上紅色虛線框是**待補**：封面的指導老師與日期、第 11 頁「組員補充其他工具與心得」。

## 三、Demo 影片（`final/video/`）

成品：`final/video/out/FUWA_FUWA_Final_Demo.mp4`（約 9 分鐘，1920×1080，無配音，燒入中英雙語字幕，另附 `.srt`）。
簡報裡內嵌的是同一支影片的複本：`final/slides/video/FUWA_FUWA_Final_Demo.mp4`。

### 怎麼來的

影片**不是手動螢幕錄影**，是用程式操作網站錄下來的：

1. **場景腳本**（`scenes/s01`～`s09`）：每個檔案是一段使用者故事，用 `d.click()`、`d.type()`、`d.scroll()` 等指令描述操作，字幕用 `d.cap("中文", "English")` 寫在動作旁邊，所以字幕時間自動對齊畫面。分鏡與每段對應的 user story 見 [storyboard.md](video/storyboard.md)。
2. **錄影**（`tools/record.py`）：用 Playwright 開本機 Chrome 執行場景腳本，截圖串流成 30fps 影片。滑鼠沿曲線移動、打字速度有快有慢、偶爾打錯再刪，看起來像真人操作。
3. **資料庫佐證**（`tools/evidence.py`）：所有場景錄完後，對資料庫執行 psql 查詢（包在 `BEGIN … ROLLBACK` 裡，不會改資料），把結果畫成截圖卡片，放在 `assets/evidence/`。用來證明資料真的寫進資料庫、限制是資料庫 trigger 在擋。
4. **剪輯**（`tools/make_video.py`）：依 `edit.json` 的順序接上片頭、每段標題卡、錄影片段、佐證截圖，用 ffmpeg 燒字幕輸出。

| 段落 | 場景檔 | 內容 |
|---|---|---|
| 1 | `s01_guest_search.py` | 訪客搜尋、商品頁、商店一覽、註冊 |
| 2 | `s02_cart.py` | 登入、購物車 |
| 3 | `s03_checkout.py` | 結帳（小計、折扣、稅、運費） |
| 4 | `s04_orders.py` | 歷史訂單、取消、退貨、評論 |
| 5 | `s05_staff_products.py` | 工作人員管理商品 |
| 6 | `s06_staff_orders.py` | 訂單狀態流轉、審核退貨 |
| 7 | `s07_discounts.py` | 三種折扣、期間重疊被 trigger 拒絕 |
| 8 | `s08_reports.py` | 銷售報表、暢銷商品 |
| 9 | `s09_admin.py` | 平台管理：帳號、角色、商店 |

### 重新錄整支影片

場景之間有先後關係（例如第 3 段結帳產生的訂單，第 4、6 段會用到），所以要**從乾淨的資料庫依序全部重錄**：

```bash
./start.sh reset
for s in final/video/scenes/s0*.py; do python3 final/video/tools/record.py "$s" --base http://localhost:5173; done
python3 final/video/tools/evidence.py
python3 final/video/tools/make_video.py final/video/edit.json
cp final/video/out/FUWA_FUWA_Final_Demo.mp4 final/slides/video/
```

整個流程約 15 分鐘。

### 常見修改

- **改字幕或操作**：改對應的 `scenes/sXX_*.py`，重錄那一段（若會影響後面場景的資料，就整支重錄），再跑 `make_video.py`。
- **只想快速看剪輯結果**：`make_video.py` 加 `--preview`，輸出低畫質版本，速度快很多。
- **看著瀏覽器跑**：`record.py` 加 `--headed`。
- **調整順序、片頭文字、加速某段**：改 `edit.json`。
- **網站改版後點不到按鈕**：場景腳本裡的 CSS selector 要跟著改；`python3 final/video/tools/explore.py alice /cart` 會列出該頁可點的元素並截圖（角色可選 guest、alice、staff、admin）。
- **佐證截圖查錯資料庫**：`evidence.py` 開頭的 `CONTAINER` 必須是 `./start.sh` 啟動的資料庫容器（目前是 `project-db-1`，可用 `docker ps` 確認）。
- 錄影與剪輯的中間產物（`recordings/`、`work/`、`out/`）不進 git，要交影片時從 `out/` 取。

場景腳本可用的所有 `d.*` 指令見 [video/README.md](video/README.md)。

## 四、AI 工具的分工

- **Claude Code**：網站前後端、SQL 與 trigger、測試、各階段報告、簡報、影片腳本。
- **Gemini（透過 Antigravity CLI）**：期末簡報的製作與匯出。
- **Codex**：Phase 4 交叉檢查 trigger 與交易的漏洞。
- 所有資料庫限制都由 `backend/tests/` 的 pytest 測試驗證（GitHub Actions 每次 push 自動執行）。AI 產出的內容由組員審查後才合併。

## 五、繳交前檢查清單

- [ ] 簡報封面補上授課教師，重新匯出 PDF／PPTX
- [ ] 影片在最新的網站與資料庫上重錄過，`final/slides/video/` 也換成新版
- [ ] GitHub Actions 的 CI 是綠燈
