# 交接說明：期末報告、Demo 影片與簡報是怎麼做的

這份文件給接手的組員：說明期末的三樣繳交物（報告、影片、簡報）從哪裡來、改了內容要怎麼重新產生。
整個 repo 的檔案索引見 [INDEX.md](../INDEX.md)，網站本身的架構與安裝見 [README.md](../README.md)。

## 一、先把環境準備好

| 需要的東西 | 用途 | 安裝方式（macOS） |
|---|---|---|
| Docker Desktop | 跑 PostgreSQL、後端、前端 | 官網下載 |
| tectonic | 編譯 LaTeX 報告（會自動下載需要的套件） | `brew install tectonic` |
| 標楷體 DFKai-SB、Times New Roman、Menlo | 報告字型 | macOS 大多內建；缺標楷體時從 Office 或學校取得 |
| Python 3 + `playwright`、`Pillow` | 錄影、截圖 | `pip install playwright pillow`（用本機 Google Chrome，不用另外下載瀏覽器） |
| Google Chrome | Playwright 錄影用的瀏覽器 | 官網下載 |
| ffmpeg | 剪輯影片 | `brew install ffmpeg` |
| Noto Sans TC Medium | 影片字幕字型，放在 `~/Library/Fonts/NotoSansTC-Medium.ttf` | Google Fonts 下載 |

啟動網站（報告截圖和影片都需要網站在跑）：

```bash
./start.sh
```

需要乾淨的示範資料時（例如重錄影片前），用這個清空資料庫重新載入：

```bash
./start.sh reset
```

網址：前端 <http://localhost:5173>，後端 API 文件 <http://localhost:8001/docs>，PostgreSQL 在 `localhost:5433`（帳密 `fuwa` / `fuwa`）。
示範帳號：`admin/admin123`、`staff/staff123`、`manager/staff123`、`alice/customer123`。

## 二、期末報告（`final/report/`）

成品：[final/report/Team13_Final_Report.pdf](report/Team13_Final_Report.pdf)

### 怎麼來的

- 用 LaTeX 寫，版面、字型、表格樣式和 Phase 1～4 的報告一樣（標楷體＋Times New Roman、`Section N` 置中標題、綠底資料表）。
- 章節依課程 Final Report 的要求排列（見 [參考範例/requirements.md](../參考範例/requirements.md) 的 Final Report 段落）。
- 內容大部分沿用 **Phase 4 報告**已修正的版本，只是重新編排成期末的章節順序；新寫的是：系統架構圖、生成式 AI 的使用、結論與未來工作、附錄。

### 檔案對照

| 檔案 | 內容 |
|---|---|
| `report.tex` | 主檔：封面、目錄、Section 1～4（簡介、系統需求、概念設計、邏輯 schema）、參考文獻，並 `\input` 下面各檔 |
| `sec_db_impl.tex` | 資料庫實作、商業規則與完整性限制 |
| `sec_normalization.tex` | Section 5 函數相依與正規化（引用 `fd_before.tex`、`fd_after.tex` 的相依圖） |
| `install.tex`、`gui.tex` | Section 6 系統使用手冊：安裝步驟、逐步操作截圖 |
| `tuning.tex` | Section 7 資料庫調校（索引前後的 EXPLAIN ANALYZE） |
| `queries.tex` | Section 8 檢視表 V1、V2 與查詢 Q1～Q4 |
| `sec_ai.tex` | Section 9 生成式 AI 的使用 |
| `sec_conclusion.tex` | Section 10 結論與未來工作 |
| `sec_appendix.tex` | 附錄：壓縮檔結構、GitHub 與線上版網址 |
| `dbshots.tex`、`freq_table.tex`、`size_table.tex` | 資料庫截圖、操作頻率表、資料量估計表 |
| `make_appendix.sh` | 打包附錄壓縮檔 |

圖片沒有複製進來，直接引用 `phase4/img/`、`phase4/ER圖/`、`phase4/schema圖/`（`report.tex` 裡的 `\graphicspath`）。

### 改內容後重新編譯

```bash
cd final/report && tectonic report.tex && cp report.pdf Team13_Final_Report.pdf
```

- **封面的「授課教師」還是「（待補）」**，改 `report.tex` 第 99 行的 `\newcommand{\instructor}{（待補）}`。
- 要更新截圖：先 `./start.sh`，再跑 `phase4/tools/` 底下的腳本（`make_db_shots.sh` 資料庫截圖、`make_query_shots.sh` 查詢結果、`make_bench_shots.sh` 效能實測、`gui_shots.py` 網站畫面），各腳本開頭有用法。截圖會覆蓋 `phase4/img/`，報告重新編譯就會套用。
- 改了 schema 後，正規化前後的函數相依圖由 `phase4/fd.py` 產生 `fd_before.tex`、`fd_after.tex`，資料量表由 `phase4/sizes.py` 產生；重新產生後要再複製一份到 `final/report/`。

### 附錄壓縮檔

```bash
bash final/report/make_appendix.sh
```

會產生 `final/report/Team13_Final_Appendix.zip`（約 32 MB，不進 git），結構依課程規定：

```
/doc        各階段報告 PDF、期末報告、期中與期末簡報（PDF／PPTX）
/project    backend、fuwafuwa-shop（不含 node_modules）、db、docs、api、docker-compose.yml、start.sh 等
README      複製自根目錄 README.md
```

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

## 四、期末簡報（`final/slides/`）

成品：[export/FUWA_FUWA_Final.pdf](slides/export/FUWA_FUWA_Final.pdf)、[.pptx](slides/export/FUWA_FUWA_Final.pptx)，以及可直接用瀏覽器開的 [index.html](slides/index.html)（內嵌 Demo 影片）。

- 簡報本體是 HTML（`index.html` + `base.css`），每頁講稿在 `notes.json`，頁面與課程要求的對照在 `outline.md`。
- 報告圖（ER、schema、函數相依）用 `tools/make_figs.py` 從 LaTeX 轉成圖片；查詢結果截圖用 `tools/query_shots.py`；schema 表格資料用 `tools/schema_data.py` 從 `01_schema.sql` 產生。
- 改完後匯出 PNG、PDF、PPTX：

```bash
python3 final/slides/tools/export.py
```

## 五、AI 工具的分工（報告第 9 章有完整說明）

- **Claude Code**：網站前後端、SQL 與 trigger、測試、各階段報告、簡報、影片腳本。
- **Gemini（透過 Antigravity CLI）**：期末報告的整合與編譯、附錄打包腳本。
- **Codex**：Phase 4 交叉檢查 trigger 與交易的漏洞。
- 所有資料庫限制都由 `backend/tests/` 的 pytest 測試驗證（GitHub Actions 每次 push 自動執行）。AI 產出的內容由組員審查後才合併。

## 六、繳交前檢查清單

- [ ] 報告封面補上授課教師
- [ ] `tectonic report.tex` 編譯無錯，`Team13_Final_Report.pdf` 已更新
- [ ] 影片在最新的網站與資料庫上重錄過，`final/slides/video/` 也換成新版
- [ ] `bash final/report/make_appendix.sh` 重新打包附錄
- [ ] GitHub Actions 的 CI 是綠燈
