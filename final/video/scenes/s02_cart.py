"""US-03, US-04 — login and shopping cart."""


async def run(d):
    P = d.page
    await d.goto("/login")
    d.cap("顧客用 loginid 與密碼登入", "The customer logs in with loginid and password")
    await d.type(P.get_by_label("帳號", exact=True), "alice")
    await d.type(P.get_by_label("密碼", exact=True), "customer123")
    await d.click(P.get_by_role("button", name="登入", exact=True), after=1.8)

    d.cap("把商品加入購物車：主食罐買 2 送 1，買 3 罐", "Add to cart: canned food is buy 2 get 1")
    await d.click(P.locator(".shop-grid__filter-chip", has_text="寵物食品"), after=1.2)
    await d.click(P.locator("a.product-card", has_text="鮭魚主食罐"), after=1.2)
    await d.click(P.get_by_role("button", name="+", exact=True), after=0.45)
    await d.click(P.get_by_role("button", name="+", exact=True), after=0.7)
    await d.click(P.get_by_role("button", name="加入購物車", exact=True), after=2.0)

    d.cap("數量不能超過庫存：輸入 20，系統限制為庫存 9", "Quantity is capped at the stock: 20 becomes 9")
    await d.nav("商品", after=1.2)
    await d.click(P.locator("a.product-card", has_text="自動餵食器"), after=1.2)
    await d.fill(P.locator("input[type=number]").first, "20", after=0.7)
    await d.press("Tab", after=0.9)
    await d.highlight(P.locator(".product-detail__stock"), sec=2.2)

    d.cap("在購物車調整數量，或移除不要的商品", "Adjust quantities or remove items in the cart")
    await d.cart(after=1.5)
    item = P.locator(".cart-page__item", has_text="羽毛逗貓棒")
    await d.click(item.get_by_role("button", name="✕ 移除"), after=2.4)
    d.end_cap()
