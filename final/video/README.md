# Final Demo 影片工作區

用程式腳本操作網站錄影，字幕在腳本裡跟著動作寫，所以字幕時間自動對齊；網站改版後重錄只要再跑一次。
沒有配音，只有燒進畫面的中英雙語字幕（另附 `.srt`）。

```
final/video/
├── tools/record.py       錄影：Playwright + Chrome 截圖串流 → 1920×1080 30fps raw.mp4 + captions.json
├── tools/make_video.py   剪輯：依 edit.json 串接片頭／片段／圖片，燒中英字幕，輸出 mp4 + srt
├── scenes/               每個使用者故事一個場景檔（_selftest.py 是不需網站的自我測試）
├── edit.json             剪輯清單（哪些片段、順序、裁切、加速、片頭字卡）
├── storyboard.md         分鏡與字幕草稿
├── assets/               psql 結果截圖、背景音樂等素材
├── raw/                  手動錄的影片（QuickTime 等）也可以放這裡一起剪
├── recordings/  work/  out/   產出（不進 git）
```

## 用法

1. 啟動網站（例如 `npm run dev`，預設 `http://localhost:5173`）。
2. 錄一個場景（加 `--headed` 可以看著它跑）：
   ```bash
   python3 final/video/tools/record.py final/video/scenes/s02_cart.py --base http://localhost:5173
   ```
3. 編輯 `edit.json` 排好順序，輸出影片（`--preview` 先快速預覽）：
   ```bash
   python3 final/video/tools/make_video.py final/video/edit.json --preview
   ```
   ```bash
   python3 final/video/tools/make_video.py final/video/edit.json
   ```
4. 自我測試（不需要網站）：
   ```bash
   python3 final/video/tools/record.py final/video/scenes/_selftest.py && python3 final/video/tools/make_video.py final/video/edit.selftest.json
   ```

## 場景檔 API（`d.*`）

每個場景以檔名（`scene_path.stem`）作為亂數種子，確保操作節奏像真人、重錄結果也可重現：

- 游標沿三次貝茲曲線以 ease-in-out 速度（約 16 ms 一幀）移動，移動時間依 Fitts's law 計算，長距離（> 400 px）略微過衝再微調回落，點擊落點取元素內部約 60% 區域。
- 點擊前有短暫懸停（120–350 ms）、按下停留（60–130 ms）與橘色波紋。
- 打字依對數常態分布決定按鍵間隔（約 110 ms、含標點與思考停頓）；非密碼 ASCII 欄位偶發相鄰鍵錯字再按 Backspace 修正；中文模擬輸入法以 2–4 字為單位分批送出。
- 捲動全程使用具慣性衰減的滾輪事件（含水平表格捲動），不使用 `scrollIntoView` 瞬移。
- `d.wait()` 與 `d.read()` 期間游標會微幅慢移，不會靜止卡死。

| 方法 | 作用 |
|---|---|
| `d.cap(zh, en)` | 從現在開始顯示這句字幕（自動結束上一句）；`d.end_cap()` 結束 |
| `d.goto(path)` | 開頁面（相對於 `--base`，僅用於場景第一個頁面） |
| `d.nav(name)` | 點擊上方導覽列連結（`商品`／`寵物小屋`／`商店`／`我的訂單`／`登入`） |
| `d.cart()` | 點擊上方導覽列的購物車圖示 |
| `d.account_menu(item)` | 開啟帳號下拉選單並點擊項目（`我的訂單`／`工作人員後台`／`平台管理`／`登出`） |
| `d.sidebar(name)` | 點擊工作人員／平台管理後台的左側選單連結 |
| `d.click(sel)` / `d.hover(sel)` | 游標沿曲線移到元素內隨機落點再點（有可見游標與點擊波紋） |
| `d.type(sel, text)` | 類真人輸入（清空時全選＋Backspace、英文偶發錯字修正、中文模擬輸入法分批輸入） |
| `d.fill(sel, value)` / `d.check(sel)` | 點擊後一次填入（如日期欄位）或勾選核取方塊 |
| `d.select(sel, value)` / `d.press(key)` | 點開下拉選單停頓後選取／按鍵 |
| `d.scroll(dy)` / `d.scroll_to(sel)` | 慣性滾輪捲動（不使用瞬移） |
| `d.highlight(sel, sec)` | 用橘框標出元素 |
| `d.read(sel, sec)` | 游標移至區塊並緩慢掃過，模擬閱讀明細或表格 |
| `d.wait(sec)` | 停留（期間游標保持微幅自然移動） |

場景檔可以定義 `async def setup(page, base)`：在開始錄影前先做（例如登入），不會出現在影片裡。

## 需求

- Python 3 + `playwright`、`Pillow`（anaconda 已有）；用本機 Google Chrome，不需另外下載瀏覽器
- Homebrew `ffmpeg`（`/opt/homebrew/bin/ffmpeg`）
- 字型：`~/Library/Fonts/NotoSansTC-Medium.ttf`
