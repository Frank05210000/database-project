# 擷取 Phase 3 SRS 5.2 節的 GUI 截圖（只瀏覽、不建立訂單、不修改資料）。
# 需要系統已用 ./start.sh reset 以示範資料啟動。用法：python3 phase3/tools/gui_shots.py [輸出資料夾，預設 phase3/img]
import os, sys
from playwright.sync_api import sync_playwright

BASE = "http://localhost:5173"
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "img")
FULL = {"gui_product"}   # 商品頁含下方的商品說明，截整頁


def login(pg, user, pw):
    pg.goto(BASE + "/login"); pg.wait_for_load_state("load"); pg.wait_for_timeout(1000)
    i = pg.locator("input"); i.nth(0).fill(user); i.nth(1).fill(pw); i.nth(1).press("Enter")
    pg.wait_for_timeout(1500)


def shot(pg, name, path=None):
    if path:
        pg.goto(BASE + path); pg.wait_for_load_state("load"); pg.wait_for_timeout(2000)
    pg.screenshot(path=f"{OUT}/{name}.png", full_page=name in FULL); print(name, pg.url)


with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome")
    new = lambda: b.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=1.5, locale="zh-TW").new_page()

    pg = new()                                  # 訪客
    shot(pg, "gui_home", "/"); shot(pg, "gui_product", "/product/9"); shot(pg, "gui_login", "/login")

    pg = new(); login(pg, "alice", "customer123")
    shot(pg, "gui_cart", "/cart")
    shot(pg, "gui_my_orders", "/my-orders"); shot(pg, "gui_order_detail", "/order/5")

    pg = new(); login(pg, "staff", "staff123")
    shot(pg, "gui_staff_orders", "/staff/orders"); shot(pg, "gui_staff_order_detail", "/staff/orders/10")
    b.close()
