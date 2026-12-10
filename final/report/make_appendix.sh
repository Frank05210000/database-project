#!/usr/bin/env bash
# 打包資料庫系統期末報告附錄壓縮檔 Team13_Final_Appendix.zip
# 結構依課程規範：/doc、/project、README
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
OUT_ZIP="$SCRIPT_DIR/Team13_Final_Appendix.zip"

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

mkdir -p "$STAGE/doc" "$STAGE/project"

# ---------- README ----------
cp "$ROOT_DIR/README.md" "$STAGE/README"

# ---------- /doc：所有階段報告與簡報 ----------
DOC_FILES=(
  "phase1/Phase1_SRS_e-Shop.pdf"
  "phase2/Phase2_SRS_e-Shop.pdf"
  "slides/FUWA_FUWA_e-Shop.pptx"
  "phase3/Team13_phase3.pdf"
  "phase4/Team13_phase4.pdf"
  "final/report/Team13_Final_Report.pdf"
  "final/slides/export/FUWA_FUWA_Final.pdf"
  "final/slides/export/FUWA_FUWA_Final.pptx"
)

for rel in "${DOC_FILES[@]}"; do
  src="$ROOT_DIR/$rel"
  if [[ -f "$src" ]]; then
    cp "$src" "$STAGE/doc/$(basename "$src")"
  else
    echo "警告：找不到文件 $rel，已略過" >&2
  fi
done

# ---------- /project：原始碼、SQL、測試、設定與影片腳本 ----------
RSYNC_EXCLUDES=(
  "--exclude=.git"
  "--exclude=.DS_Store"
  "--exclude=node_modules"
  "--exclude=dist"
  "--exclude=__pycache__"
  "--exclude=.venv"
  "--exclude=.pytest_cache"
  "--exclude=*.pyc"
  "--exclude=.env*"
  "--exclude=recordings"
  "--exclude=work"
  "--exclude=out"
)

for dir in backend fuwafuwa-shop db docs api; do
  if [[ -d "$ROOT_DIR/$dir" ]]; then
    rsync -a "${RSYNC_EXCLUDES[@]}" "$ROOT_DIR/$dir" "$STAGE/project/"
  fi
done

# 額外查詢與檢視表 SQL（Section 8）
if [[ -d "$ROOT_DIR/phase4/sql_q" ]]; then
  mkdir -p "$STAGE/project/phase4"
  rsync -a "${RSYNC_EXCLUDES[@]}" "$ROOT_DIR/phase4/sql_q" "$STAGE/project/phase4/"
fi

# Demo 影片錄製腳本與工具（不含大型錄影產出）
if [[ -d "$ROOT_DIR/final/video" ]]; then
  mkdir -p "$STAGE/project/final/video"
  for sub in scenes tools; do
    if [[ -d "$ROOT_DIR/final/video/$sub" ]]; then
      rsync -a "${RSYNC_EXCLUDES[@]}" "$ROOT_DIR/final/video/$sub" "$STAGE/project/final/video/"
    fi
  done
  for f in README.md storyboard.md edit.json; do
    if [[ -f "$ROOT_DIR/final/video/$f" ]]; then
      cp "$ROOT_DIR/final/video/$f" "$STAGE/project/final/video/"
    fi
  done
fi

# 根目錄設定與啟動檔
for file in docker-compose.yml start.sh requirements.txt vercel.json; do
  if [[ -f "$ROOT_DIR/$file" ]]; then
    cp "$ROOT_DIR/$file" "$STAGE/project/$file"
  fi
done

# ---------- 壓縮輸出 ----------
rm -f "$OUT_ZIP"
(cd "$STAGE" && zip -qr "$OUT_ZIP" README doc project)

echo "已建立：$OUT_ZIP ($(du -h "$OUT_ZIP" | awk '{print $1}'))"
