"""US-01, US-02 — guest search, store browse, and registration."""


async def run(d):
    P = d.page
    await d.goto("/")
    d.cap("訪客不用登入，就能用關鍵字搜尋商品", "Guests can search by keyword without logging in")
    await d.type(P.get_by_placeholder("搜尋商品名稱或說明…"), "貓")
    await d.click(P.get_by_role("button", name="🔍 搜尋"), after=1.8)

    d.cap("商品頁顯示價格、庫存、所屬商店與活動折扣", "Product pages show price, stock, store and event discount")
    await d.click(P.locator("a.product-card", has_text="貓抓板跳台"), after=1.5)
    await d.read(P.locator(".product-detail__buy-panel"), 1.6)
    await d.scroll(150, after=1.4)

    d.cap("也可以從商店一覽挑選特定分店", "Guests can also browse products by store")
    await d.nav("商店", after=1.6)
    await d.click(P.locator("a.store-card", has_text="台北信義店"), after=1.6)

    d.cap("分店篩選同時顯示商店資訊與顧客評價", "Store filter shows store details and customer reviews")
    await d.read(P.locator(".shop-grid__store-card"), 1.2)
    await d.click(P.locator("button.shop-grid__reviews-toggle"), after=0.8)
    await d.read(P.locator(".shop-grid__reviews-panel"), 1.8)

    d.cap("想購買時，先註冊成為顧客", "To buy, a guest first registers as a customer")
    await d.nav("登入", after=1.0)
    await d.click(P.get_by_text("立即註冊"), after=1.0)
    await d.type(P.get_by_label("帳號", exact=True), "alice")
    await d.type(P.get_by_label("姓名", exact=True), "王小丹")
    await d.type(P.get_by_label("密碼", exact=True), "demo1234")
    await d.type(P.get_by_label("電子信箱"), "dan@example.com")
    await d.type(P.get_by_label("地址"), "台北市大安區忠孝東路三段 1 號")

    d.cap("loginid 重複時，資料庫的 UNIQUE 限制會拒絕", "A duplicate loginid is rejected by UNIQUE")
    await d.click(P.get_by_role("button", name="註冊並登入"), after=1.0)
    await d.scroll_to(P.locator(".error-message"), after=0.5)
    await d.highlight(P.locator(".error-message"), sec=2.2)

    d.cap("換一個 loginid 就能註冊並登入", "With a new loginid, registration succeeds")
    await d.type(P.get_by_label("帳號", exact=True), "demo_dan")
    await d.click(P.get_by_role("button", name="註冊並登入"), after=2.8)
    d.end_cap()
