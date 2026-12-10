-- FUWA FUWA e-Shop：trigger（Phase 3 SRS 4.3 節「完整性限制的實作」）
-- 跨表交易規則（結帳扣庫存、訂單／退貨至少一項明細、核准或取消回補庫存）由後端在單一交易內保證；
-- 以下 trigger 負責資料庫層的狀態與完整性防線，後端於交易開始時以 SET LOCAL app.user_id 帶入操作者。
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

-- ---------- 角色與工作人員商店隸屬（BR-02、BR-21） ----------
CREATE OR REPLACE FUNCTION trg_user_role_no_update() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'BR-02：角色不可直接修改，請刪除後重新指派';
END $$ LANGUAGE plpgsql;

CREATE TRIGGER user_role_no_update BEFORE UPDATE ON user_role
    FOR EACH ROW EXECUTE FUNCTION trg_user_role_no_update();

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

-- ---------- 商品：自動更新 updated_at；已有訂單紀錄不可更換商店（BR-03） ----------
CREATE OR REPLACE FUNCTION trg_product_touch() RETURNS trigger AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER product_touch BEFORE UPDATE ON product
    FOR EACH ROW EXECUTE FUNCTION trg_product_touch();

CREATE OR REPLACE FUNCTION trg_product_store_immutable() RETURNS trigger AS $$
BEGIN
    IF NEW.store_id <> OLD.store_id AND EXISTS (
            SELECT 1 FROM order_item WHERE product_id = OLD.product_id) THEN
        RAISE EXCEPTION 'BR-03：商品已有訂單紀錄，不可變更所屬商店';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER product_store_immutable BEFORE UPDATE OF store_id ON product
    FOR EACH ROW EXECUTE FUNCTION trg_product_store_immutable();

-- ---------- 購物車：只有啟用中的顧客能加入（BR-21），數量不得超過庫存（BR-06） ----------
CREATE OR REPLACE FUNCTION trg_cart_item_check() RETURNS trigger AS $$
DECLARE v_stock INT; v_listed BOOLEAN;
BEGIN
    IF NOT fn_has_active_role(NEW.user_id, 'customer') THEN
        RAISE EXCEPTION 'BR-21：只有啟用中的顧客可以使用購物車';
    END IF;
    SELECT stock, is_listed INTO v_stock, v_listed
    FROM product WHERE product_id = NEW.product_id;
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

-- ---------- 訂單：只有啟用中的顧客能下單（BR-21）；成立後金額與明細凍結（BR-08） ----------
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

CREATE OR REPLACE FUNCTION trg_orders_immutable() RETURNS trigger AS $$
BEGIN
    IF NEW.order_id IS DISTINCT FROM OLD.order_id
       OR NEW.user_id IS DISTINCT FROM OLD.user_id
       OR NEW.order_time IS DISTINCT FROM OLD.order_time
       OR NEW.paid_at IS DISTINCT FROM OLD.paid_at
       OR NEW.recipient_name IS DISTINCT FROM OLD.recipient_name
       OR NEW.recipient_phone IS DISTINCT FROM OLD.recipient_phone
       OR NEW.recipient_address IS DISTINCT FROM OLD.recipient_address
       OR NEW.subtotal IS DISTINCT FROM OLD.subtotal
       OR NEW.discount_total IS DISTINCT FROM OLD.discount_total
       OR NEW.tax IS DISTINCT FROM OLD.tax
       OR NEW.shipping_fee IS DISTINCT FROM OLD.shipping_fee
       OR NEW.total IS DISTINCT FROM OLD.total THEN
        RAISE EXCEPTION 'BR-08：訂單成立後僅可更新狀態，不可修改其他欄位';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER orders_immutable BEFORE UPDATE ON orders
    FOR EACH ROW EXECUTE FUNCTION trg_orders_immutable();

-- 訂單明細與折扣紀錄：僅允許於建立父訂單的同一交易內新增，成立後不可新增、修改或刪除。
-- 建立訂單時由 AFTER INSERT trigger 把 order_id 記入交易層級設定 fuwa.new_orders（交易結束即失效）；
-- 不使用 orders.xmin，因為對訂單做任何 UPDATE（即使值不變）都會產生新的資料列版本而改變 xmin。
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

CREATE OR REPLACE FUNCTION trg_order_detail_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION 'BR-08：訂單明細與折扣紀錄成立後不可修改';
    ELSIF TG_OP = 'INSERT' THEN
        IF NOT fn_order_created_in_tx(NEW.order_id) THEN
            RAISE EXCEPTION 'BR-08：訂單成立後不可再新增明細或折扣紀錄';
        END IF;
        RETURN NEW;
    ELSE
        -- 父訂單已刪除（ON DELETE CASCADE）或仍在建立訂單的交易內才可刪除
        IF EXISTS (SELECT 1 FROM orders WHERE order_id = OLD.order_id)
           AND NOT fn_order_created_in_tx(OLD.order_id) THEN
            RAISE EXCEPTION 'BR-08：訂單成立後不可刪除明細或折扣紀錄';
        END IF;
        RETURN OLD;
    END IF;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER order_item_guard BEFORE INSERT OR UPDATE OR DELETE ON order_item
    FOR EACH ROW EXECUTE FUNCTION trg_order_detail_guard();
CREATE TRIGGER order_discount_guard BEFORE INSERT OR UPDATE OR DELETE ON order_discount
    FOR EACH ROW EXECUTE FUNCTION trg_order_detail_guard();

-- ---------- 訂單狀態流轉（BR-19、BR-21、BR-25） ----------
CREATE OR REPLACE FUNCTION trg_orders_status_check() RETURNS trigger AS $$
DECLARE v_actor INT; v_staff_store INT;
BEGIN
    IF NEW.status = OLD.status THEN
        RETURN NEW;
    END IF;
    IF OLD.status IN ('cancelled', 'returned') THEN
        RAISE EXCEPTION 'BR-19：訂單已是最終狀態 %，不可再變更', OLD.status;
    END IF;
    IF NOT ((OLD.status, NEW.status) IN (('received', 'processing'), ('processing', 'shipping'),
                                         ('shipping', 'closed'), ('received', 'cancelled'))
            OR (NEW.status = 'returned'
                AND OLD.status IN ('processing', 'shipping', 'closed'))) THEN
        RAISE EXCEPTION 'BR-19：訂單狀態不可由 % 變更為 %', OLD.status, NEW.status;
    END IF;
    -- BR-21：檢查操作者身分、帳號啟用狀態與商店權限
    v_actor := fn_actor();
    IF v_actor IS NULL THEN
        RAISE EXCEPTION 'BR-21：變更訂單狀態須以 app.user_id 指定操作者';
    END IF;
    IF NEW.status = 'cancelled' THEN
        IF v_actor <> NEW.user_id OR NOT fn_has_active_role(v_actor, 'customer') THEN
            RAISE EXCEPTION 'BR-21：只有下單且啟用中的顧客可以取消訂單';
        END IF;
    ELSE
        IF NOT fn_has_active_role(v_actor, 'staff') THEN
            RAISE EXCEPTION 'BR-21：只有啟用中的工作人員可以更新訂單狀態';
        END IF;
        SELECT store_id INTO v_staff_store FROM store_staff WHERE user_id = v_actor;
        IF v_staff_store IS NOT NULL AND (
            NOT EXISTS (SELECT 1 FROM order_item WHERE order_id = NEW.order_id) OR
            EXISTS (
                SELECT 1 FROM order_item oi
                JOIN product p ON p.product_id = oi.product_id
                WHERE oi.order_id = NEW.order_id AND p.store_id <> v_staff_store
            )
        ) THEN
            RAISE EXCEPTION 'BR-21：跨店或其他商店的訂單只能由總部工作人員變更狀態';
        END IF;
    END IF;
    IF NEW.status IN ('processing', 'shipping', 'closed') AND EXISTS (
            SELECT 1 FROM return_request
            WHERE order_id = NEW.order_id AND status = 'pending') THEN
        RAISE EXCEPTION 'BR-25：訂單有待審核的退貨申請，不可更新狀態';
    END IF;
    IF NEW.status = 'returned' AND NOT EXISTS (
            SELECT 1 FROM return_request
            WHERE order_id = NEW.order_id AND status = 'approved') THEN
        RAISE EXCEPTION 'BR-19：沒有已核准的退貨申請，不可改為 returned';
    END IF;
    IF NEW.status = 'returned' AND EXISTS (
            SELECT 1 FROM order_item oi
            WHERE oi.order_id = NEW.order_id
              AND oi.quantity > COALESCE((
                    SELECT SUM(ri.return_qty)
                    FROM return_item ri
                    JOIN return_request rr ON rr.return_id = ri.return_id
                    WHERE rr.status = 'approved'
                      AND ri.order_id = oi.order_id
                      AND ri.item_no = oi.item_no), 0)) THEN
        RAISE EXCEPTION 'BR-19：訂單尚有商品未退貨，不可改為 returned';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER orders_status_check BEFORE UPDATE OF status ON orders
    FOR EACH ROW EXECUTE FUNCTION trg_orders_status_check();

-- 自動寫入狀態歷程（DR-07）：新增訂單固定記為下單顧客；狀態更新時記操作者
CREATE OR REPLACE FUNCTION trg_orders_status_log() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND NEW.status = OLD.status THEN
        RETURN NEW;
    END IF;
    INSERT INTO order_status_history (order_id, seq_no, status, changed_at, changed_by)
    VALUES (NEW.order_id,
            COALESCE((SELECT MAX(seq_no) FROM order_status_history
                      WHERE order_id = NEW.order_id), 0) + 1,
            NEW.status,
            CASE WHEN TG_OP = 'INSERT' THEN NEW.order_time ELSE now() END,
            CASE WHEN TG_OP = 'INSERT' THEN NEW.user_id
                 ELSE COALESCE(fn_actor(), NEW.user_id) END);
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER orders_status_log AFTER INSERT OR UPDATE OF status ON orders
    FOR EACH ROW EXECUTE FUNCTION trg_orders_status_log();

-- ---------- 退貨申請與明細（BR-21、BR-25、BR-26） ----------
CREATE OR REPLACE FUNCTION trg_return_request_insert() RETURNS trigger AS $$
DECLARE v_status TEXT; v_owner INT; v_actor INT;
BEGIN
    SELECT status, user_id INTO v_status, v_owner
    FROM orders WHERE order_id = NEW.order_id;
    v_actor := fn_actor();
    IF v_actor IS NULL THEN
        RAISE EXCEPTION 'BR-21：提出退貨申請須以 app.user_id 指定操作者';
    END IF;
    IF v_actor <> v_owner OR NOT fn_has_active_role(v_actor, 'customer') THEN
        RAISE EXCEPTION 'BR-21：只有下單且啟用中的顧客可以提出退貨申請';
    END IF;
    IF v_status NOT IN ('processing', 'shipping', 'closed') THEN
        RAISE EXCEPTION 'BR-25：只有 processing、shipping、closed 的訂單可以申請退貨（目前為 %）',
            v_status;
    END IF;
    IF NEW.status <> 'pending' THEN
        RAISE EXCEPTION 'BR-25：新的退貨申請必須是 pending';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER return_request_insert BEFORE INSERT ON return_request
    FOR EACH ROW EXECUTE FUNCTION trg_return_request_insert();

CREATE OR REPLACE FUNCTION trg_return_request_update() RETURNS trigger AS $$
DECLARE v_actor INT; v_staff_store INT;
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
            RAISE EXCEPTION 'BR-21：審核退貨申請須以 app.user_id 指定操作者';
        END IF;
        IF v_actor <> NEW.processed_by THEN
            RAISE EXCEPTION 'BR-21：審核操作者須與 processed_by 一致';
        END IF;
        IF NOT fn_has_active_role(NEW.processed_by, 'staff') THEN
            RAISE EXCEPTION 'BR-21：只有啟用中的工作人員可以處理退貨申請';
        END IF;
        SELECT store_id INTO v_staff_store
        FROM store_staff WHERE user_id = NEW.processed_by;
        IF v_staff_store IS NOT NULL AND (
            NOT EXISTS (SELECT 1 FROM return_item WHERE return_id = NEW.return_id) OR
            EXISTS (
                SELECT 1 FROM return_item ri
                JOIN order_item oi ON oi.order_id = ri.order_id AND oi.item_no = ri.item_no
                JOIN product p ON p.product_id = oi.product_id
                WHERE ri.return_id = NEW.return_id AND p.store_id <> v_staff_store
            )
        ) THEN
            RAISE EXCEPTION 'BR-21：跨店或其他商店的退貨申請只能由總部工作人員審核';
        END IF;
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER return_request_update BEFORE UPDATE ON return_request
    FOR EACH ROW EXECUTE FUNCTION trg_return_request_update();

CREATE OR REPLACE FUNCTION trg_return_request_delete() RETURNS trigger AS $$
BEGIN
    IF OLD.status <> 'pending' THEN
        RAISE EXCEPTION 'BR-25：已處理的退貨申請（%）不可刪除', OLD.status;
    END IF;
    RETURN OLD;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER return_request_delete BEFORE DELETE ON return_request
    FOR EACH ROW EXECUTE FUNCTION trg_return_request_delete();

CREATE OR REPLACE FUNCTION trg_return_item_check() RETURNS trigger AS $$
DECLARE v_qty INT; v_status TEXT;
BEGIN
    IF TG_OP = 'UPDATE' AND (
            NEW.return_id <> OLD.return_id
            OR NEW.order_id <> OLD.order_id
            OR NEW.item_no <> OLD.item_no) THEN
        RAISE EXCEPTION 'BR-25：退貨明細的退貨編號、訂單編號與明細序號不可修改';
    END IF;
    SELECT quantity INTO v_qty
    FROM order_item WHERE order_id = NEW.order_id AND item_no = NEW.item_no;
    IF NEW.return_qty > v_qty THEN
        RAISE EXCEPTION 'BR-25：退貨數量 % 超過購買數量 %', NEW.return_qty, v_qty;
    END IF;
    SELECT status INTO v_status FROM return_request WHERE return_id = NEW.return_id;
    IF TG_OP = 'INSERT' THEN
        IF v_status <> 'pending' THEN
            RAISE EXCEPTION 'BR-25：已處理的退貨申請不可再新增商品';
        END IF;
        IF NEW.refund_amount IS NOT NULL THEN
            RAISE EXCEPTION 'BR-26：退貨申請尚未核准，不可設定退款金額';
        END IF;
    ELSE
        IF NEW.return_qty <> OLD.return_qty AND v_status <> 'pending' THEN
            RAISE EXCEPTION 'BR-25：已處理的退貨申請不可再修改退貨數量';
        END IF;
        IF NEW.refund_amount IS DISTINCT FROM OLD.refund_amount THEN
            IF OLD.refund_amount IS NOT NULL THEN
                RAISE EXCEPTION 'BR-26：退貨明細的退款金額寫入後不可修改';
            END IF;
            IF v_status <> 'approved' THEN
                RAISE EXCEPTION 'BR-26：只有已核准的退貨申請可以寫入退款金額';
            END IF;
        END IF;
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER return_item_check BEFORE INSERT OR UPDATE ON return_item
    FOR EACH ROW EXECUTE FUNCTION trg_return_item_check();

CREATE OR REPLACE FUNCTION trg_return_item_delete() RETURNS trigger AS $$
DECLARE v_status TEXT;
BEGIN
    SELECT status INTO v_status FROM return_request WHERE return_id = OLD.return_id;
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
    IF NOT EXISTS (
            SELECT 1 FROM order_item oi JOIN product p ON p.product_id = oi.product_id
            WHERE oi.order_id = NEW.order_id AND p.store_id = NEW.store_id) THEN
        RAISE EXCEPTION 'BR-24：這筆訂單沒有購買該商店的商品';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER store_review_insert BEFORE INSERT ON store_review
    FOR EACH ROW EXECUTE FUNCTION trg_store_review_insert();

-- ---------- 折扣代碼不可修改（BR-18）；特殊活動適用商品規則（BR-13、DMS-F-004） ----------
CREATE OR REPLACE FUNCTION trg_discount_code_immutable() RETURNS trigger AS $$
BEGIN
    IF NEW.discount_code <> OLD.discount_code OR NEW.discount_type <> OLD.discount_type THEN
        RAISE EXCEPTION 'BR-18：折扣代碼與類型建立後不可修改';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER discount_code_immutable BEFORE UPDATE ON discount
    FOR EACH ROW EXECUTE FUNCTION trg_discount_code_immutable();

-- Phase 3：允許 discount 期間 ON UPDATE CASCADE 同步，但禁止改動 product_id 或 discount_code
CREATE OR REPLACE FUNCTION trg_product_discount_no_rekey() RETURNS trigger AS $$
BEGIN
    IF NEW.product_id <> OLD.product_id OR NEW.discount_code <> OLD.discount_code THEN
        RAISE EXCEPTION 'BR-13：適用商品關聯不可直接修改商品或折扣代碼，請刪除後重新指派';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER product_discount_no_rekey BEFORE UPDATE ON product_discount
    FOR EACH ROW EXECUTE FUNCTION trg_product_discount_no_rekey();

CREATE OR REPLACE FUNCTION trg_event_keep_product() RETURNS trigger AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM discount
               WHERE discount_code = OLD.discount_code AND discount_type = 'special_event')
       AND NOT EXISTS (SELECT 1 FROM product_discount
                       WHERE discount_code = OLD.discount_code) THEN
        RAISE EXCEPTION 'DMS-F-004：特殊活動折扣 % 至少須保留一項適用商品', OLD.discount_code;
    END IF;
    RETURN NULL;
END $$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER product_discount_keep_one AFTER DELETE ON product_discount
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_event_keep_product();

-- ---------- 至少保留一位啟用中的平台管理員（BR-02） ----------
CREATE OR REPLACE FUNCTION trg_keep_one_admin() RETURNS trigger AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM user_role r JOIN users u ON u.user_id = r.user_id
                   WHERE r.role = 'admin' AND u.is_active) THEN
        RAISE EXCEPTION 'AAS：系統至少要保留一位啟用中的平台管理員';
    END IF;
    RETURN NULL;
END $$ LANGUAGE plpgsql;

CREATE CONSTRAINT TRIGGER user_role_keep_admin AFTER DELETE OR UPDATE ON user_role
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_keep_one_admin();
CREATE CONSTRAINT TRIGGER users_keep_admin AFTER UPDATE OF is_active ON users
    DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION trg_keep_one_admin();
