-- FUWA FUWA e-Shop：trigger（Phase 2 SRS 4.3 節「需要 trigger 或交易處理的規則」）
-- BR-13 在 3NF 後也改由 trigger 檢查（product_discount_check、discount_period_check）。
-- BR-06 / BR-07 的結帳交易在後端 app/services/checkout.py 以 SELECT … FOR UPDATE 實作；
-- 以下 trigger 是資料庫層的最後一道防線，就算繞過後端直接改資料也會被拒絕。
-- 所有違規都以 RAISE EXCEPTION（SQLSTATE P0001）回報，訊息以規則編號開頭，後端轉成 HTTP 409。

-- 目前操作的使用者：後端在交易開始時執行 SET LOCAL app.user_id = <id>
CREATE OR REPLACE FUNCTION fn_actor() RETURNS INT AS $$
    SELECT NULLIF(current_setting('app.user_id', true), '')::INT
$$ LANGUAGE sql STABLE;

CREATE OR REPLACE FUNCTION fn_has_role(p_user INT, p_role TEXT) RETURNS BOOLEAN AS $$
    SELECT EXISTS (SELECT 1 FROM user_role WHERE user_id = p_user AND role = p_role)
$$ LANGUAGE sql STABLE;

CREATE OR REPLACE FUNCTION fn_has_active_role(p_user INT, p_role TEXT) RETURNS BOOLEAN AS $$
    SELECT EXISTS (
        SELECT 1 FROM user_role r JOIN users u ON u.user_id = r.user_id
        WHERE r.user_id = p_user AND r.role = p_role AND u.is_active
    )
$$ LANGUAGE sql STABLE;

-- ---------- 工作人員商店隸屬（BR-21） ----------
CREATE OR REPLACE FUNCTION trg_store_staff_check() RETURNS trigger AS $$
BEGIN
    IF NOT fn_has_role(NEW.user_id, 'staff') THEN
        RAISE EXCEPTION 'BR-21：只有工作人員可以設定隸屬商店';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER store_staff_check BEFORE INSERT OR UPDATE ON store_staff
    FOR EACH ROW EXECUTE FUNCTION trg_store_staff_check();

CREATE OR REPLACE FUNCTION trg_staff_role_cleanup() RETURNS trigger AS $$
BEGIN
    IF OLD.role = 'staff' THEN
        DELETE FROM store_staff WHERE user_id = OLD.user_id;
    END IF;
    RETURN OLD;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER staff_role_cleanup AFTER DELETE ON user_role
    FOR EACH ROW EXECUTE FUNCTION trg_staff_role_cleanup();

CREATE OR REPLACE FUNCTION trg_user_role_no_update() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'BR-02：角色不可直接修改，請刪除後重新指派';
END $$ LANGUAGE plpgsql;

CREATE TRIGGER user_role_no_update BEFORE UPDATE ON user_role
    FOR EACH ROW EXECUTE FUNCTION trg_user_role_no_update();

-- ---------- 商品：自動更新 updated_at ----------
CREATE OR REPLACE FUNCTION trg_product_touch() RETURNS trigger AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER product_touch BEFORE UPDATE ON product
    FOR EACH ROW EXECUTE FUNCTION trg_product_touch();

-- ---------- 商品有訂單紀錄後不可變更所屬商店（BR-20） ----------
CREATE OR REPLACE FUNCTION trg_product_store_check() RETURNS trigger AS $$
BEGIN
    IF NEW.store_id <> OLD.store_id
       AND EXISTS (SELECT 1 FROM order_item WHERE product_id = OLD.product_id) THEN
        RAISE EXCEPTION 'BR-20：商品已有訂單紀錄，不可變更所屬商店';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER product_store_check BEFORE UPDATE OF store_id ON product
    FOR EACH ROW EXECUTE FUNCTION trg_product_store_check();

-- ---------- 購物車：只有啟用中的顧客能加入（BR-21），數量不得超過庫存（BR-06） ----------
CREATE OR REPLACE FUNCTION trg_cart_item_check() RETURNS trigger AS $$
DECLARE v_stock INT; v_listed BOOLEAN;
BEGIN
    IF NOT fn_has_active_role(NEW.user_id, 'customer') THEN
        RAISE EXCEPTION 'BR-21：只有啟用中的顧客可以使用購物車';
    END IF;
    SELECT stock, is_listed INTO v_stock, v_listed FROM product WHERE product_id = NEW.product_id;
    IF NOT v_listed THEN
        RAISE EXCEPTION 'PMS：商品已下架，不能加入購物車';
    END IF;
    IF NEW.quantity > v_stock THEN
        RAISE EXCEPTION 'BR-06：購買數量 % 超過目前庫存 %', NEW.quantity, v_stock;
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER cart_item_check BEFORE INSERT OR UPDATE ON cart_item
    FOR EACH ROW EXECUTE FUNCTION trg_cart_item_check();

-- ---------- 訂單：只有啟用中的顧客能下單（BR-21） ----------
CREATE OR REPLACE FUNCTION trg_orders_insert_check() RETURNS trigger AS $$
BEGIN
    IF NOT fn_has_active_role(NEW.user_id, 'customer') THEN
        RAISE EXCEPTION 'BR-21：只有啟用中的顧客可以下單';
    END IF;
    IF NEW.status <> 'received' THEN
        RAISE EXCEPTION 'OMS-F-004：新訂單的狀態必須是 received';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER orders_insert_check BEFORE INSERT ON orders
    FOR EACH ROW EXECUTE FUNCTION trg_orders_insert_check();

-- ---------- 訂單金額與明細建立後不可修改（BR-08） ----------
CREATE OR REPLACE FUNCTION trg_orders_immutable() RETURNS trigger AS $$
BEGIN
    IF (NEW.order_id, NEW.user_id, NEW.order_time, NEW.recipient_name, NEW.recipient_phone,
        NEW.recipient_address, NEW.subtotal, NEW.discount_total, NEW.tax, NEW.shipping_fee,
        NEW.paid_at) IS DISTINCT FROM
       (OLD.order_id, OLD.user_id, OLD.order_time, OLD.recipient_name, OLD.recipient_phone,
        OLD.recipient_address, OLD.subtotal, OLD.discount_total, OLD.tax, OLD.shipping_fee,
        OLD.paid_at) THEN
        RAISE EXCEPTION 'BR-08：訂單建立後僅可變更狀態，其餘欄位不可修改';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER orders_immutable BEFORE UPDATE ON orders
    FOR EACH ROW EXECUTE FUNCTION trg_orders_immutable();

-- 建立訂單時由 AFTER INSERT trigger 把 order_id 記入交易層級設定 fuwa.new_orders（交易結束即失效），
-- 明細與折扣紀錄只能在同一交易內新增或刪除。不使用 orders.xmin：對訂單做任何 UPDATE（即使值不變）
-- 都會產生新的資料列版本而改變 xmin，使已成立的訂單被誤判為「本交易建立」。
CREATE OR REPLACE FUNCTION fn_order_created_in_tx(p_order_id INT) RETURNS boolean AS $$
    SELECT position(',' || p_order_id || ',' IN COALESCE(current_setting('fuwa.new_orders', true), '')) > 0;
$$ LANGUAGE sql STABLE;

CREATE OR REPLACE FUNCTION trg_orders_mark_new() RETURNS trigger AS $$
BEGIN
    PERFORM set_config('fuwa.new_orders',
                       COALESCE(NULLIF(current_setting('fuwa.new_orders', true), ''), ',')
                       || NEW.order_id || ',', true);
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER orders_mark_new AFTER INSERT ON orders
    FOR EACH ROW EXECUTE FUNCTION trg_orders_mark_new();

CREATE OR REPLACE FUNCTION trg_order_detail_insert() RETURNS trigger AS $$
BEGIN
    IF NOT fn_order_created_in_tx(NEW.order_id) THEN
        RAISE EXCEPTION 'BR-08：訂單建立後不可再新增明細或折扣紀錄';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION trg_order_detail_delete() RETURNS trigger AS $$
BEGIN
    -- 父訂單已刪除（ON DELETE CASCADE）或仍在建立訂單的交易內才可刪除
    IF EXISTS (SELECT 1 FROM orders WHERE order_id = OLD.order_id)
       AND NOT fn_order_created_in_tx(OLD.order_id) THEN
        RAISE EXCEPTION 'BR-08：訂單建立後不可刪除明細或折扣紀錄';
    END IF;
    RETURN OLD;
END $$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION trg_order_detail_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'BR-08：訂單明細與折扣紀錄建立後不可修改';
END $$ LANGUAGE plpgsql;

CREATE TRIGGER order_item_insert BEFORE INSERT ON order_item
    FOR EACH ROW EXECUTE FUNCTION trg_order_detail_insert();
CREATE TRIGGER order_item_delete BEFORE DELETE ON order_item
    FOR EACH ROW EXECUTE FUNCTION trg_order_detail_delete();
CREATE TRIGGER order_item_immutable BEFORE UPDATE ON order_item
    FOR EACH ROW EXECUTE FUNCTION trg_order_detail_immutable();
CREATE TRIGGER order_discount_insert BEFORE INSERT ON order_discount
    FOR EACH ROW EXECUTE FUNCTION trg_order_detail_insert();
CREATE TRIGGER order_discount_delete BEFORE DELETE ON order_discount
    FOR EACH ROW EXECUTE FUNCTION trg_order_detail_delete();
CREATE TRIGGER order_discount_immutable BEFORE UPDATE ON order_discount
    FOR EACH ROW EXECUTE FUNCTION trg_order_detail_immutable();

-- ---------- 訂單狀態流轉（BR-19、BR-21、BR-25） ----------
CREATE OR REPLACE FUNCTION trg_orders_status_check() RETURNS trigger AS $$
DECLARE v_actor INT; v_store INT;
BEGIN
    IF NEW.status = OLD.status THEN
        RETURN NEW;
    END IF;
    IF OLD.status IN ('cancelled', 'returned') THEN
        RAISE EXCEPTION 'BR-19：訂單已是最終狀態 %，不可再變更', OLD.status;
    END IF;
    IF NOT ((OLD.status, NEW.status) IN (('received', 'processing'), ('processing', 'shipping'),
                                         ('shipping', 'closed'), ('received', 'cancelled'))
            OR (NEW.status = 'returned' AND OLD.status IN ('processing', 'shipping', 'closed'))) THEN
        RAISE EXCEPTION 'BR-19：訂單狀態不可由 % 變更為 %', OLD.status, NEW.status;
    END IF;
    -- BR-21：操作者由後端以 SET LOCAL app.user_id 帶入；取消只能由下單的顧客，其餘只能由工作人員
    v_actor := fn_actor();
    IF v_actor IS NULL THEN
        RAISE EXCEPTION 'BR-21：變更訂單狀態須以 app.user_id 指定操作者';
    END IF;
    IF NEW.status = 'cancelled' THEN
        IF v_actor <> NEW.user_id THEN
            RAISE EXCEPTION 'BR-21：只有下單的顧客可以取消訂單';
        END IF;
        IF NOT fn_has_active_role(v_actor, 'customer') THEN
            RAISE EXCEPTION 'BR-21：只有啟用中的顧客可以取消訂單';
        END IF;
    ELSE
        IF NOT fn_has_active_role(v_actor, 'staff') THEN
            RAISE EXCEPTION 'BR-21：只有工作人員可以更新訂單狀態';
        END IF;
        SELECT store_id INTO v_store FROM store_staff WHERE user_id = v_actor;
        IF v_store IS NOT NULL AND (
            NOT EXISTS (SELECT 1 FROM order_item WHERE order_id = NEW.order_id)
            OR EXISTS (
                SELECT 1 FROM order_item oi JOIN product p ON p.product_id = oi.product_id
                WHERE oi.order_id = NEW.order_id AND p.store_id <> v_store
            )
        ) THEN
            RAISE EXCEPTION 'BR-21：跨店或其他商店的訂單僅能由總部工作人員變更狀態';
        END IF;
    END IF;
    IF NEW.status IN ('processing', 'shipping', 'closed') AND EXISTS (
            SELECT 1 FROM return_request WHERE order_id = NEW.order_id AND status = 'pending') THEN
        RAISE EXCEPTION 'BR-25：訂單有待審核的退貨申請，不可更新狀態';
    END IF;
    IF NEW.status = 'returned' AND NOT EXISTS (
            SELECT 1 FROM return_request WHERE order_id = NEW.order_id AND status = 'approved') THEN
        RAISE EXCEPTION 'BR-19：沒有已核准的退貨申請，不可改為 returned';
    END IF;
    IF NEW.status = 'returned' AND EXISTS (
            SELECT 1 FROM order_item oi
            WHERE oi.order_id = NEW.order_id
              AND oi.quantity > COALESCE((
                    SELECT ri.return_qty
                    FROM return_item ri JOIN return_request rr ON rr.order_id = ri.order_id
                    WHERE rr.status = 'approved' AND ri.order_id = oi.order_id
                      AND ri.item_no = oi.item_no), 0)) THEN
        RAISE EXCEPTION 'BR-19：訂單尚有商品未退貨，不可改為 returned';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER orders_status_check BEFORE UPDATE OF status ON orders
    FOR EACH ROW EXECUTE FUNCTION trg_orders_status_check();

-- 自動寫入狀態歷程（DR-07）：新增訂單與每次狀態變更都記一筆
CREATE OR REPLACE FUNCTION trg_orders_status_log() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND NEW.status = OLD.status THEN
        RETURN NEW;
    END IF;
    INSERT INTO order_status_history (order_id, seq_no, status, changed_at, changed_by)
    VALUES (NEW.order_id,
            COALESCE((SELECT MAX(seq_no) FROM order_status_history WHERE order_id = NEW.order_id), 0) + 1,
            NEW.status,
            CASE WHEN TG_OP = 'INSERT' THEN NEW.order_time ELSE now() END,
            CASE WHEN TG_OP = 'INSERT' THEN NEW.user_id ELSE COALESCE(fn_actor(), NEW.user_id) END);
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER orders_status_log AFTER INSERT OR UPDATE OF status ON orders
    FOR EACH ROW EXECUTE FUNCTION trg_orders_status_log();

-- ---------- 退貨申請（BR-25、BR-21） ----------
CREATE OR REPLACE FUNCTION trg_return_request_insert() RETURNS trigger AS $$
DECLARE v_status TEXT; v_owner INT; v_actor INT;
BEGIN
    SELECT status, user_id INTO v_status, v_owner FROM orders WHERE order_id = NEW.order_id;
    IF v_status NOT IN ('processing', 'shipping', 'closed') THEN
        RAISE EXCEPTION 'BR-25：只有 processing、shipping、closed 的訂單可以申請退貨（目前為 %）', v_status;
    END IF;
    IF NEW.status <> 'pending' THEN
        RAISE EXCEPTION 'BR-25：新的退貨申請必須是 pending';
    END IF;
    v_actor := fn_actor();
    IF v_actor IS NULL THEN
        RAISE EXCEPTION 'BR-21：申請退貨須以 app.user_id 指定操作者';
    END IF;
    IF v_actor <> v_owner THEN
        RAISE EXCEPTION 'BR-21：只有下單的顧客可以申請退貨';
    END IF;
    IF NOT fn_has_active_role(v_actor, 'customer') THEN
        RAISE EXCEPTION 'BR-21：只有啟用中的顧客可以申請退貨';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER return_request_insert BEFORE INSERT ON return_request
    FOR EACH ROW EXECUTE FUNCTION trg_return_request_insert();

CREATE OR REPLACE FUNCTION trg_return_request_update() RETURNS trigger AS $$
DECLARE v_actor INT; v_store INT;
BEGIN
    IF OLD.status <> 'pending' THEN
        RAISE EXCEPTION 'BR-25：退貨申請已處理（%），不可再變更', OLD.status;
    END IF;
    IF NEW.order_id <> OLD.order_id THEN
        RAISE EXCEPTION 'BR-25：退貨申請不可改到其他訂單';
    END IF;
    IF NEW.status <> 'pending' THEN
        v_actor := fn_actor();
        IF v_actor IS NULL THEN
            RAISE EXCEPTION 'BR-21：處理退貨申請須以 app.user_id 指定操作者';
        END IF;
        IF NEW.processed_by IS DISTINCT FROM v_actor THEN
            RAISE EXCEPTION 'BR-21：退貨處理者須與目前操作者一致';
        END IF;
        IF NOT fn_has_active_role(v_actor, 'staff') THEN
            RAISE EXCEPTION 'BR-21：只有工作人員可以處理退貨申請';
        END IF;
        SELECT store_id INTO v_store FROM store_staff WHERE user_id = v_actor;
        IF v_store IS NOT NULL AND (
            NOT EXISTS (SELECT 1 FROM return_item WHERE order_id = NEW.order_id)
            OR EXISTS (
                SELECT 1 FROM return_item ri
                JOIN order_item oi ON oi.order_id = ri.order_id AND oi.item_no = ri.item_no
                JOIN product p ON p.product_id = oi.product_id
                WHERE ri.order_id = NEW.order_id AND p.store_id <> v_store
            )
        ) THEN
            RAISE EXCEPTION 'BR-21：跨店或其他商店的退貨僅能由總部工作人員審核';
        END IF;
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER return_request_update BEFORE UPDATE ON return_request
    FOR EACH ROW EXECUTE FUNCTION trg_return_request_update();

CREATE OR REPLACE FUNCTION trg_return_request_delete() RETURNS trigger AS $$
BEGIN
    IF OLD.status <> 'pending' THEN
        RAISE EXCEPTION 'BR-25：退貨申請已處理（%），不可刪除', OLD.status;
    END IF;
    RETURN OLD;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER return_request_delete BEFORE DELETE ON return_request
    FOR EACH ROW EXECUTE FUNCTION trg_return_request_delete();

CREATE OR REPLACE FUNCTION trg_return_item_insert() RETURNS trigger AS $$
DECLARE v_qty INT; v_status TEXT;
BEGIN
    IF TG_OP = 'UPDATE' AND (NEW.order_id <> OLD.order_id OR NEW.item_no <> OLD.item_no) THEN
        RAISE EXCEPTION 'BR-25：退貨明細的訂單與項次不可修改';
    END IF;
    SELECT quantity INTO v_qty FROM order_item WHERE order_id = NEW.order_id AND item_no = NEW.item_no;
    IF NEW.return_qty > v_qty THEN
        RAISE EXCEPTION 'BR-25：退貨數量 % 超過購買數量 %', NEW.return_qty, v_qty;
    END IF;
    SELECT status INTO v_status FROM return_request WHERE order_id = NEW.order_id;
    -- 新增明細或修改退貨數量時，申請必須還在待審核
    IF TG_OP = 'INSERT' OR NEW.return_qty <> OLD.return_qty THEN
        IF v_status <> 'pending' THEN
            RAISE EXCEPTION 'BR-25：已處理的退貨申請不可再新增或修改商品';
        END IF;
    END IF;
    IF NEW.refund_amount IS NOT NULL AND v_status <> 'approved' THEN
        RAISE EXCEPTION 'BR-25：只有已核准的退貨申請可以設定退款金額';
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.refund_amount IS DISTINCT FROM OLD.refund_amount
       AND OLD.refund_amount IS NOT NULL THEN
        RAISE EXCEPTION 'BR-25：退貨明細的退款金額核定後不可修改';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER return_item_insert BEFORE INSERT OR UPDATE ON return_item
    FOR EACH ROW EXECUTE FUNCTION trg_return_item_insert();

CREATE OR REPLACE FUNCTION trg_return_item_delete() RETURNS trigger AS $$
DECLARE v_status TEXT;
BEGIN
    SELECT status INTO v_status FROM return_request WHERE order_id = OLD.order_id;
    IF v_status IS NOT NULL AND v_status <> 'pending' THEN
        RAISE EXCEPTION 'BR-25：已處理的退貨申請不可刪除退貨明細';
    END IF;
    RETURN OLD;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER return_item_delete BEFORE DELETE ON return_item
    FOR EACH ROW EXECUTE FUNCTION trg_return_item_delete();

-- ---------- 商店評價（BR-24，選配） ----------
CREATE OR REPLACE FUNCTION trg_store_review_insert() RETURNS trigger AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM orders WHERE order_id = NEW.order_id AND status = 'closed') THEN
        RAISE EXCEPTION 'BR-24：只能評價狀態為 closed 的訂單';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM order_item oi JOIN product p ON p.product_id = oi.product_id
                   WHERE oi.order_id = NEW.order_id AND p.store_id = NEW.store_id) THEN
        RAISE EXCEPTION 'BR-24：這筆訂單沒有購買該商店的商品';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER store_review_insert BEFORE INSERT OR UPDATE OF order_id, store_id ON store_review
    FOR EACH ROW EXECUTE FUNCTION trg_store_review_insert();

-- ---------- 折扣代碼建立後不可修改（BR-18） ----------
CREATE OR REPLACE FUNCTION trg_discount_code_immutable() RETURNS trigger AS $$
BEGIN
    IF NEW.discount_code <> OLD.discount_code OR NEW.discount_type <> OLD.discount_type THEN
        RAISE EXCEPTION 'BR-18：折扣代碼與類型建立後不可修改';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER discount_code_immutable BEFORE UPDATE ON discount
    FOR EACH ROW EXECUTE FUNCTION trg_discount_code_immutable();

-- ---------- 特殊活動折扣適用商品（BR-13、BR-16、DMS-F-008） ----------
-- 3NF 後 product_discount 不再存期間，改由 trigger 檢查：
--   (a) 只有 special_event 折扣能指定商品；(b) 同一商品啟用中的特殊活動折扣期間（含首尾兩日）不得重疊。
-- 以 pg_advisory_xact_lock(product_id) 鎖住商品，避免兩筆交易同時通過檢查。
CREATE OR REPLACE FUNCTION fn_check_event_overlap(p_product INT, p_code TEXT, p_start DATE, p_end DATE)
RETURNS VOID AS $$
DECLARE v_conflict TEXT; v_name TEXT;
BEGIN
    PERFORM pg_advisory_xact_lock(p_product);
    SELECT d.discount_code INTO v_conflict
    FROM product_discount pd JOIN discount d ON d.discount_code = pd.discount_code
    WHERE pd.product_id = p_product
      AND pd.discount_code <> p_code
      AND d.is_active
      AND daterange(d.start_date, d.end_date, '[]') && daterange(p_start, p_end, '[]')
    ORDER BY d.discount_code
    LIMIT 1;
    IF v_conflict IS NOT NULL THEN
        SELECT name INTO v_name FROM product WHERE product_id = p_product;
        RAISE EXCEPTION 'BR-13：商品「%」在此期間已有特殊活動折扣 %，期間不得重疊', v_name, v_conflict;
    END IF;
END $$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION trg_product_discount_check() RETURNS trigger AS $$
DECLARE v_type TEXT; v_start DATE; v_end DATE; v_active BOOLEAN;
BEGIN
    SELECT discount_type, start_date, end_date, is_active
    INTO v_type, v_start, v_end, v_active
    FROM discount WHERE discount_code = NEW.discount_code FOR SHARE;
    IF v_type IS DISTINCT FROM 'special_event' THEN
        RAISE EXCEPTION 'BR-13：只有特殊活動折扣可以指定適用商品（% 是 %）', NEW.discount_code, v_type;
    END IF;
    IF v_active THEN
        PERFORM fn_check_event_overlap(NEW.product_id, NEW.discount_code, v_start, v_end);
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER product_discount_check BEFORE INSERT ON product_discount
    FOR EACH ROW EXECUTE FUNCTION trg_product_discount_check();

CREATE OR REPLACE FUNCTION trg_product_discount_no_update() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'BR-16：特殊活動適用商品不可直接修改，請刪除後重新指定';
END $$ LANGUAGE plpgsql;

CREATE TRIGGER product_discount_no_update BEFORE UPDATE ON product_discount
    FOR EACH ROW EXECUTE FUNCTION trg_product_discount_no_update();

-- 修改折扣期間或重新啟用時，對這個折扣套用的每一項商品重新檢查重疊
CREATE OR REPLACE FUNCTION trg_discount_period_check() RETURNS trigger AS $$
DECLARE r RECORD;
BEGIN
    IF NOT NEW.is_active THEN
        RETURN NEW;
    END IF;
    IF NEW.start_date = OLD.start_date AND NEW.end_date = OLD.end_date AND OLD.is_active THEN
        RETURN NEW;
    END IF;
    FOR r IN SELECT product_id FROM product_discount WHERE discount_code = NEW.discount_code
             ORDER BY product_id LOOP
        PERFORM fn_check_event_overlap(r.product_id, NEW.discount_code, NEW.start_date, NEW.end_date);
    END LOOP;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER discount_period_check BEFORE UPDATE OF start_date, end_date, is_active ON discount
    FOR EACH ROW EXECUTE FUNCTION trg_discount_period_check();

-- 特殊活動折扣至少保留一項適用商品（BR-16、DMS-F-004）；刪除折扣本身時連帶刪除不擋
CREATE OR REPLACE FUNCTION trg_product_discount_keep_one() RETURNS trigger AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM discount
               WHERE discount_code = OLD.discount_code AND discount_type = 'special_event')
       AND NOT EXISTS (SELECT 1 FROM product_discount WHERE discount_code = OLD.discount_code) THEN
        RAISE EXCEPTION 'BR-16：特殊活動折扣 % 至少須保留一項適用商品', OLD.discount_code;
    END IF;
    RETURN NULL;
END $$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER product_discount_keep_one AFTER DELETE ON product_discount
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_product_discount_keep_one();

-- ---------- 至少保留一位啟用中的平台管理員 ----------
CREATE OR REPLACE FUNCTION trg_keep_one_admin() RETURNS trigger AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM user_role r JOIN users u ON u.user_id = r.user_id
                   WHERE r.role = 'admin' AND u.is_active) THEN
        RAISE EXCEPTION 'AAS：系統至少要保留一位啟用中的平台管理員';
    END IF;
    RETURN NULL;
END $$ LANGUAGE plpgsql;

-- 修改角色或啟用狀態前先取得同一把鎖，讓兩位管理員同時停用彼此時排隊檢查（避免 write skew）
CREATE OR REPLACE FUNCTION trg_admin_change_lock() RETURNS trigger AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('fuwa_keep_one_admin'));
    RETURN COALESCE(NEW, OLD);
END $$ LANGUAGE plpgsql;

CREATE TRIGGER user_role_admin_lock BEFORE DELETE OR UPDATE ON user_role
    FOR EACH ROW EXECUTE FUNCTION trg_admin_change_lock();
CREATE TRIGGER users_admin_lock BEFORE UPDATE OF is_active ON users
    FOR EACH ROW EXECUTE FUNCTION trg_admin_change_lock();

CREATE CONSTRAINT TRIGGER user_role_keep_admin AFTER DELETE OR UPDATE ON user_role
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_keep_one_admin();
CREATE CONSTRAINT TRIGGER users_keep_admin AFTER UPDATE OF is_active ON users
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_keep_one_admin();
