# Final Demo 簡報

沿用期中簡報（`slides/index.html`）的 FUWA FUWA 風格與敘事結構：條紋遮雨棚、奶油底色、橘棕配色、插畫角色、每頁一個 kicker、一句中文主張＋英文副標、圓角卡片、頁尾資料來源與頁碼。全份共 **13 頁**，每頁聚焦一個重點。

| # | 頁面標題 | 課程要求對應（`參考範例/requirements.md`） |
|---|---|---|
| 1 | 封面（專題名稱、第 13 組組員、指導老師／日期待補） | 封面 |
| 2 | 期中以來改了什麼（4 項核心指標＋4 大進展） | 期中 → 期末演進 |
| 3 | 修訂後的使用者故事（19 則故事、門市權限與 DB 對應） | 修訂後的 user stories |
| 4 | 修訂後的系統架構（SPA → FastAPI → PostgreSQL 16＋雲端／本機部署） | 修訂後的系統架構 |
| 5 | 修訂後的 ER Model（9 實體、14 關係，＋WORKS_AT、refund_total） | 修訂後的 ER model |
| 6 | 修訂後的 Schema（16 張表、5 處修訂，由 `01_schema.sql` 自動產生） | 修訂後的 schema |
| 7 | 函數相依與正規化（13 BCNF + 3 違反 → 16 張表全達 BCNF） | 函數相依（FD + normalization） |
| 8 | 資料庫如何守規則（31 CHECK、21 FK、32 Trigger、10 索引＋調校實測） | SQL 完整性實作 |
| 9 | 檢視表實作（V1 `v_store_daily_sales`、V2 `v_product_sales`＋實測結果） | SQL 查詢與 view 實作 |
| 10 | 複雜查詢實作（Q1–Q4：聚合、GROUP BY、HAVING、ORDER BY、巢狀查詢） | SQL 查詢與 view 實作 |
| 11 | 生成式 AI 的使用（Claude Code、Codex、Gemini 分工與驗證流程） | 生成式 AI 的使用 |
| 12 | Demo 影片（8:54，`video/FUWA_FUWA_Final_Demo.mp4`）＋Live Demo 網址 | Demo 影片、Live Demo |
| 13 | 結論、未來工作與 Thank you / Q&A | 結論／收尾 |

## 檔案

- `index.html`：簡報本體（← → 換頁、F 全螢幕、點圖放大）；共用期中樣式 `base.css`
- `schema_data.js`：由 `tools/schema_data.py` 直接解析 `db/init/01_schema.sql` 產生
- `notes.json`：13 頁講稿，匯出 PPTX 時自動寫入備忘稿
- `export/FUWA_FUWA_Final.pdf`、`export/FUWA_FUWA_Final.pptx`、`export/slide_01.png`～`slide_13.png`：匯出成果

## 重新產生

```bash
./start.sh reset                                                      # 重設為乾淨示範資料
python3 final/slides/tools/make_figs.py                               # ER、schema、FD 圖（phase4/*.tex → PNG）
python3 final/slides/tools/schema_data.py                             # 從 db/init/01_schema.sql 產生 schema_data.js
python3 final/slides/tools/query_shots.py --container project-db-1    # 跑 V1/V2/Q1–Q4（BEGIN…ROLLBACK 不改資料）
python3 final/slides/tools/export.py                                  # 匯出 PNG、PDF、PPTX
```

## 待補（頁面上以紅色虛線框標示）

- 第 1 頁：指導老師、日期
- 第 11 頁：組員補充使用過的其他 AI 工具與心得
