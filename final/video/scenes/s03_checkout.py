"""US-05, US-06, US-07 — checkout."""
import pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from _common import login


async def setup(page, base):
    await login(page, base, "alice")


async def run(d):
    P = d.page
    await d.goto("/cart", wait=1.2)
    d.cap("購物車：寵物床 1 件、主食罐 3 罐", "Cart: one pet bed and three cans")
    await d.read(P.locator(".cart-page__items"), 1.8)
    await d.click(P.get_by_role("button", name=re.compile("^前往結帳")), after=0.3)

    d.cap("結帳頁列出小計、折扣、稅、運費與總額", "Checkout shows subtotal, discounts, tax, shipping, total")
    await d.wait(1.4)
    await d.scroll_to(P.get_by_role("heading", name="金額明細"), after=0.8)
    await d.highlight(P.locator(".order-summary"), sec=2.6)

    d.cap("自動套用買 2 送 1、冬季 95 折與免運", "Buy 2 get 1, 5% seasonal and free shipping stack")
    await d.read(P.locator(".order-summary"), 3.2)

    d.cap("確認付款後建立訂單，狀態為 received", "After payment the order is created as “received”")
    await d.click(P.get_by_role("button", name=re.compile("^確認付款")), after=1.0)
    await d.scroll_to(P.locator(".success-container h1"), after=2.2)
    d.cap("同一筆交易中扣庫存、清空購物車", "Stock is deducted and the cart cleared in one transaction")
    await d.read(P.locator(".success-container"), 2.8)
    d.end_cap()
