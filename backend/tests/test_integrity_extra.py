"""Codex 交叉驗證後補上的測試：金額邊界、直接改資料庫的 UPDATE 漏洞、操作者檢查與併發。"""
import threading
from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import SessionLocal, set_actor
from app.models import CartItem, Product, ReturnRequest, User
from app.services import orders as svc
from app.services.pricing import quote
from tests.conftest import login

DAY = date(2026, 11, 22)


def clean_discounts(db, *rows):
    """停用種子折扣，換成測試自己的折扣（期間很長，不受日期影響）。"""
    db.execute(text("UPDATE discount SET is_active = false"))
    for code, dtype, rate, min_amount, buy, free in rows:
        db.execute(text("INSERT INTO discount (discount_code, discount_type, description, start_date, end_date, "
                        "rate, min_amount, buy_qty, free_qty) VALUES (:c, :t, 'test', '2000-01-01', '2099-12-31', "
                        ":r, :m, :b, :f)"), {"c": code, "t": dtype, "r": rate, "m": min_amount, "b": buy, "f": free})
    db.commit()


def new_product(db, price: int, stock: int = 100) -> Product:
    pid = db.execute(text("INSERT INTO product (store_id, name, price, stock) VALUES (1, 'T', :p, :s) "
                          "RETURNING product_id"), {"p": price, "s": stock}).scalar()
    db.commit()
    return db.get(Product, pid)


# ---------------- 金額邊界（BR-10、BR-12、BR-16） ----------------

def test_buy_x_get_y_groups_and_remainder(db):
    clean_discounts(db, ("EVT-T", "special_event", None, None, 2, 1))
    p = new_product(db, 100)
    db.execute(text("INSERT INTO product_discount VALUES (:p, 'EVT-T')"), {"p": p.product_id})
    db.commit()
    assert quote(db, [(p, 2)], DAY).event_discount == 0      # 不足一組
    assert quote(db, [(p, 3)], DAY).event_discount == 100    # 剛好一組
    assert quote(db, [(p, 5)], DAY).event_discount == 100    # 一組＋餘 2 件
    assert quote(db, [(p, 7)], DAY).event_discount == 200    # 兩組＋餘 1 件


def test_free_shipping_threshold_uses_discounted_amount(db):
    clean_discounts(db, ("SHP-T", "shipping", None, 1000, None, None))
    assert quote(db, [(new_product(db, 1000), 1)], DAY).shipping_discount == 100    # 剛好達門檻
    assert quote(db, [(new_product(db, 999), 1)], DAY).shipping_discount == 0
    clean_discounts(db, ("SHP-T2", "shipping", None, 1000, None, None), ("SEA-T", "seasonal", 0.1, None, None, None))
    q = quote(db, [(new_product(db, 1050), 1)], DAY)                                # 小計過門檻，折扣後 945 未達
    assert (q.subtotal, q.tax_base, q.shipping_discount) == (1050, 945, 0)


def test_multiple_shipping_policies_any_threshold(db):
    clean_discounts(db, ("SHP-A", "shipping", None, 2000, None, None), ("SHP-B", "shipping", None, 500, None, None))
    q = quote(db, [(new_product(db, 600), 1)], DAY)
    assert q.shipping_discount == 100
    assert [a.discount_code for a in q.applied] == ["SHP-B"]


def test_tax_rounds_half_up(db):
    clean_discounts(db)
    assert quote(db, [(new_product(db, 10), 1)], DAY).tax == 1       # 0.5 → 1
    assert quote(db, [(new_product(db, 30), 1)], DAY).tax == 2       # 1.5 → 2


# ---------------- DMS 驗證（BR-15、BR-16、BR-17） ----------------

@pytest.mark.parametrize("body", [
    {"discount_type": "seasonal", "rate": 0},
    {"discount_type": "seasonal", "rate": 1},
    {"discount_type": "special_event", "buy_qty": 0, "free_qty": 1, "product_ids": [1]},
    {"discount_type": "special_event", "buy_qty": 2, "product_ids": [1]},
    {"discount_type": "special_event", "rate": 0.1, "buy_qty": 2, "free_qty": 1, "product_ids": [1]},
    {"discount_type": "special_event", "product_ids": [1]},
    {"discount_type": "seasonal", "rate": 0.1, "product_ids": [1]},
])
def test_invalid_discount_rules_rejected(client, staff_h, body):
    payload = {"description": "x", "start_date": "2030-01-01", "end_date": "2030-01-31", **body}
    assert client.post("/api/discounts/", headers=staff_h, json=payload).status_code in (409, 422)


def test_second_return_after_rejection_rejected(client, alice_h, staff_h, db):
    alice, staff = db.get(User, 4), db.get(User, 2)
    db.add(CartItem(user_id=4, product_id=1, quantity=1))
    db.commit()
    o = svc.checkout(db, alice, "a", "b", "c")
    svc.advance_status(db, o, staff, "processing")
    db.commit()
    body = {"order_id": o.order_id, "reason": "x", "items": [{"item_no": 1, "return_qty": 1}]}
    rid = client.post("/api/returns/", headers=alice_h, json=body).json()["return_id"]
    assert client.post(f"/api/returns/{rid}/reject", headers=staff_h, json={"reject_reason": "不符"}).status_code == 200
    r = client.post("/api/returns/", headers=alice_h, json=body)
    assert r.status_code == 409 and "BR-25" in r.text


# ---------------- 直接改資料庫的漏洞（trigger） ----------------

def _processing_order(db, items=((1, 2),)):
    alice, staff = db.get(User, 4), db.get(User, 2)
    for pid, q in items:
        db.add(CartItem(user_id=4, product_id=pid, quantity=q))
    db.commit()
    o = svc.checkout(db, alice, "a", "b", "c")
    svc.advance_status(db, o, staff, "processing")
    db.commit()
    return o


def test_status_update_requires_staff_actor(db):
    o = _processing_order(db)
    with pytest.raises(DBAPIError, match="BR-21：變更訂單狀態須以 app.user_id"):
        db.execute(text("UPDATE orders SET status='shipping' WHERE order_id=:o"), {"o": o.order_id})
    db.rollback()
    set_actor(db, 4)  # 顧客不能推進狀態
    with pytest.raises(DBAPIError, match="BR-21：只有工作人員"):
        db.execute(text("UPDATE orders SET status='shipping' WHERE order_id=:o"), {"o": o.order_id})
    db.rollback()


def test_cancel_only_by_owner(db):
    db.add(CartItem(user_id=4, product_id=1, quantity=1))
    db.commit()
    o = svc.checkout(db, db.get(User, 4), "a", "b", "c")
    db.commit()
    set_actor(db, 5)  # bob 不能取消 alice 的訂單
    with pytest.raises(DBAPIError, match="BR-21：只有下單的顧客"):
        db.execute(text("UPDATE orders SET status='cancelled' WHERE order_id=:o"), {"o": o.order_id})
    db.rollback()


def test_returned_requires_approved_return(db):
    o = _processing_order(db)
    set_actor(db, 2)
    with pytest.raises(DBAPIError, match="BR-19：沒有已核准的退貨申請"):
        db.execute(text("UPDATE orders SET status='returned' WHERE order_id=:o"), {"o": o.order_id})
    db.rollback()


def test_return_item_and_request_updates_guarded(db):
    o = _processing_order(db)
    rr = svc.create_return(db, o, "x", [(1, 1)])
    db.commit()
    with pytest.raises(DBAPIError, match="BR-25：退貨數量"):
        db.execute(text("UPDATE return_item SET return_qty = 9 WHERE order_id=:o"), {"o": o.order_id})
    db.rollback()
    svc.approve_return(db, db.get(ReturnRequest, rr.return_id), db.get(User, 2))
    db.commit()
    with pytest.raises(DBAPIError, match="BR-25：退貨申請已處理"):
        db.execute(text("UPDATE return_request SET refund_total = 0 WHERE order_id=:o"), {"o": o.order_id})
    db.rollback()
    with pytest.raises(DBAPIError, match="BR-25：已處理的退貨申請"):
        db.execute(text("UPDATE return_item SET return_qty = 2 WHERE order_id=:o"), {"o": o.order_id})
    db.rollback()


def test_review_update_cannot_move_to_unpurchased_store(db):
    o = _processing_order(db)  # 只買了商店 1 的商品
    staff = db.get(User, 2)
    svc.advance_status(db, o, staff, "shipping")
    svc.advance_status(db, o, staff, "closed")
    db.commit()
    db.execute(text("INSERT INTO store_review (order_id, store_id, rating) VALUES (:o, 1, 5)"), {"o": o.order_id})
    db.commit()
    with pytest.raises(DBAPIError, match="BR-24"):
        db.execute(text("UPDATE store_review SET store_id = 2 WHERE order_id=:o"), {"o": o.order_id})
    db.rollback()


def test_customer_deletion_blocked_when_referenced(db):
    db.add(CartItem(user_id=4, product_id=1, quantity=1))
    db.commit()
    svc.checkout(db, db.get(User, 4), "a", "b", "c")
    db.commit()
    with pytest.raises(DBAPIError):                       # BR-20：有訂單的顧客不能刪除
        db.execute(text("DELETE FROM users WHERE user_id = 4"))
    db.rollback()


def test_staff_cannot_use_admin_endpoints(client, staff_h):
    assert client.get("/api/admin/users", headers=staff_h).status_code == 403
    assert client.post("/api/admin/users", headers=staff_h, json={}).status_code in (403, 422)


# ---------------- 併發（兩個資料庫連線同時操作） ----------------

def _run_parallel(*fns):
    barrier = threading.Barrier(len(fns))
    results = [None] * len(fns)

    def wrap(i, fn):
        s = SessionLocal()
        try:
            barrier.wait()
            results[i] = fn(s)
            s.commit()
        except (HTTPException, DBAPIError) as e:
            s.rollback()
            results[i] = e
        finally:
            s.close()

    threads = [threading.Thread(target=wrap, args=(i, f)) for i, f in enumerate(fns)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def test_concurrent_checkout_same_cart_creates_one_order(db):
    db.add(CartItem(user_id=4, product_id=1, quantity=2))
    db.commit()
    stock_before = db.get(Product, 1).stock

    def go(s):
        return svc.checkout(s, s.get(User, 4), "a", "b", "c").order_id

    results = _run_parallel(go, go)
    assert sum(isinstance(r, int) for r in results) == 1
    assert any(isinstance(r, HTTPException) and "BR-07" in r.detail for r in results)
    db.expire_all()
    assert db.get(Product, 1).stock == stock_before - 2


def test_concurrent_double_approve_only_once(db):
    o = _processing_order(db)
    rid = svc.create_return(db, o, "x", [(1, 2)]).return_id
    db.commit()
    stock_before = db.get(Product, 1).stock

    def go(s):
        return svc.approve_return(s, s.get(ReturnRequest, rid), s.get(User, 2)).status

    results = _run_parallel(go, go)
    assert results.count("approved") == 1
    db.expire_all()
    assert db.get(Product, 1).stock == stock_before + 2      # 只回補一次


def test_concurrent_cancel_and_checkout_keep_stock_correct(db):
    db.add(CartItem(user_id=4, product_id=1, quantity=3))
    db.commit()
    o = svc.checkout(db, db.get(User, 4), "a", "b", "c")
    db.add(CartItem(user_id=5, product_id=1, quantity=1))
    db.commit()
    stock_before = db.get(Product, 1).stock

    results = _run_parallel(
        lambda s: svc.cancel_order(s, s.get(type(o), o.order_id), s.get(User, 4)).status,
        lambda s: svc.checkout(s, s.get(User, 5), "a", "b", "c").order_id)
    assert results[0] == "cancelled" and isinstance(results[1], int)
    db.expire_all()
    assert db.get(Product, 1).stock == stock_before + 3 - 1


def test_concurrent_admins_cannot_disable_each_other(db):
    """admin(1) 與 manager(3) 是僅有的兩位管理員，同時停用對方時至少一筆要失敗。"""
    def disable(uid):
        def fn(s):
            s.execute(text("UPDATE users SET is_active = false WHERE user_id = :u"), {"u": uid})
            s.commit()
            return "ok"
        return fn

    results = _run_parallel(disable(3), disable(1))
    assert results.count("ok") == 1
    db.expire_all()
    assert db.execute(text("SELECT count(*) FROM users u JOIN user_role r USING (user_id) "
                           "WHERE r.role = 'admin' AND u.is_active")).scalar() == 1


def test_login_unaffected(client):
    assert login(client, "alice", "customer123")


def test_inactive_users_blocked_by_db_triggers(db):
    """停用中的使用者在資料庫層也不可操作購物車、下單、變更訂單狀態或審核退貨（BR-21）。"""
    # carol (6) 是已停用的顧客
    with pytest.raises(DBAPIError, match="BR-21"):
        db.execute(text("INSERT INTO cart_item (user_id, product_id, quantity) VALUES (6, 1, 1)"))
    db.rollback()
    with pytest.raises(DBAPIError, match="BR-21"):
        db.execute(text(
            "INSERT INTO orders (user_id, recipient_name, recipient_phone, recipient_address, "
            "subtotal, discount_total, tax, shipping_fee, paid_at) "
            "VALUES (6, 'x', '09', 't', 100, 0, 5, 100, now())"
        ))
    db.rollback()

    # 顧客下單後被停用，不可取消訂單
    db.add(CartItem(user_id=4, product_id=1, quantity=1))
    db.commit()
    o_recv = svc.checkout(db, db.get(User, 4), "a", "b", "c")
    db.commit()
    o_proc = _processing_order(db)
    rr = svc.create_return(db, o_proc, "x", [(1, 1)])
    db.commit()

    db.execute(text("UPDATE users SET is_active = false WHERE user_id IN (2, 4)"))
    db.commit()

    set_actor(db, 4)
    with pytest.raises(DBAPIError, match="BR-21"):
        db.execute(text("UPDATE orders SET status = 'cancelled' WHERE order_id = :o"), {"o": o_recv.order_id})
    db.rollback()

    set_actor(db, 2)
    with pytest.raises(DBAPIError, match="BR-21"):
        db.execute(text("UPDATE orders SET status = 'shipping' WHERE order_id = :o"), {"o": o_proc.order_id})
    db.rollback()

    set_actor(db, 2)
    with pytest.raises(DBAPIError, match="BR-21"):
        db.execute(text(
            "UPDATE return_request SET status='approved', processed_by=2, "
            "processed_at=now(), refund_total=100 WHERE return_id=:r"
        ), {"r": rr.return_id})
    db.rollback()

    # 停用中的工作人員仍保有 staff 角色，可維護 store_staff 指派
    db.execute(text("INSERT INTO store_staff (user_id, store_id) VALUES (2, 1)"))
    db.commit()


def test_return_request_check_and_post_process_guards(db):
    """退貨三態 CHECK、核准/拒絕後不可改 refund_amount、不可刪除明細或退貨申請（BR-25）。"""
    # 1. pending 狀態可刪除 return_request（連帶刪 return_item）
    o0 = _processing_order(db)
    rr0 = svc.create_return(db, o0, "cancel pending", [(1, 1)])
    db.commit()
    db.execute(text("DELETE FROM return_request WHERE return_id = :r"), {"r": rr0.return_id})
    db.commit()

    # 2. 核准前（pending）：識別欄位不可改、refund_amount 不可設為非 NULL
    o1 = _processing_order(db, items=((1, 1), (2, 1)))
    rr1 = svc.create_return(db, o1, "approved", [(1, 1)])
    db.commit()
    with pytest.raises(DBAPIError, match="BR-25"):
        db.execute(text("UPDATE return_item SET item_no = 2 WHERE order_id = :o AND item_no = 1"), {"o": o1.order_id})
    db.rollback()
    with pytest.raises(DBAPIError, match="BR-25"):
        db.execute(text("UPDATE return_item SET refund_amount = 10 WHERE order_id = :o AND item_no = 1"), {"o": o1.order_id})
    db.rollback()
    with pytest.raises(DBAPIError, match="BR-25"):
        db.execute(text(
            "INSERT INTO return_item (order_id, item_no, return_qty, refund_amount) VALUES (:o, 2, 1, 10)"
        ), {"o": o1.order_id})
    db.rollback()
    set_actor(db, 2)
    with pytest.raises(DBAPIError):  # processed_at NULL 違反三態 CHECK
        db.execute(text(
            "UPDATE return_request SET status='approved', processed_by=2, "
            "processed_at=NULL, refund_total=100 WHERE return_id=:r"
        ), {"r": rr1.return_id})
    db.rollback()
    set_actor(db, 2)
    with pytest.raises(DBAPIError):  # refund_total NULL 違反三態 CHECK
        db.execute(text(
            "UPDATE return_request SET status='approved', processed_by=2, "
            "processed_at=now(), refund_total=NULL WHERE return_id=:r"
        ), {"r": rr1.return_id})
    db.rollback()

    svc.approve_return(db, db.get(ReturnRequest, rr1.return_id), db.get(User, 2))
    db.commit()
    with pytest.raises(DBAPIError, match="BR-25"):
        db.execute(text("UPDATE return_item SET refund_amount = 0 WHERE order_id = :o"), {"o": o1.order_id})
    db.rollback()
    with pytest.raises(DBAPIError, match="BR-25"):
        db.execute(text("DELETE FROM return_item WHERE order_id = :o"), {"o": o1.order_id})
    db.rollback()
    with pytest.raises(DBAPIError, match="BR-25"):
        db.execute(text("DELETE FROM return_request WHERE return_id = :r"), {"r": rr1.return_id})
    db.rollback()

    # 3. 拒絕後：不可設 refund_amount、不可刪 return_item、不可刪 return_request
    o2 = _processing_order(db)
    rr2 = svc.create_return(db, o2, "rejected", [(1, 1)])
    db.commit()
    set_actor(db, 2)
    with pytest.raises(DBAPIError):  # rejected 不可帶 refund_total
        db.execute(text(
            "UPDATE return_request SET status='rejected', processed_by=2, "
            "processed_at=now(), reject_reason='no', refund_total=0 WHERE return_id=:r"
        ), {"r": rr2.return_id})
    db.rollback()

    svc.reject_return(db, db.get(ReturnRequest, rr2.return_id), db.get(User, 2), "不符合退貨條件")
    db.commit()
    with pytest.raises(DBAPIError, match="BR-25"):
        db.execute(text("UPDATE return_item SET refund_amount = 10 WHERE order_id = :o"), {"o": o2.order_id})
    db.rollback()
    with pytest.raises(DBAPIError, match="BR-25"):
        db.execute(text("DELETE FROM return_item WHERE order_id = :o"), {"o": o2.order_id})
    db.rollback()
    with pytest.raises(DBAPIError, match="BR-25"):
        db.execute(text("DELETE FROM return_request WHERE return_id = :r"), {"r": rr2.return_id})
    db.rollback()


def test_last_admin_update_user_role_blocked(db):
    """user_role 禁止直接 UPDATE（BR-02），且 DELETE 最後一位啟用中管理員會被阻擋（AAS）。"""
    db.execute(text("UPDATE users SET is_active = false WHERE user_id = 3"))
    db.commit()

    with pytest.raises(DBAPIError, match="BR-02"):
        db.execute(text("UPDATE user_role SET role = 'staff' WHERE user_id = 1 AND role = 'admin'"))
    db.rollback()

    with pytest.raises(DBAPIError, match="BR-02"):
        db.execute(text("UPDATE user_role SET user_id = 6 WHERE user_id = 1 AND role = 'admin'"))
    db.rollback()

    with pytest.raises(DBAPIError, match="AAS"):
        db.execute(text("DELETE FROM user_role WHERE user_id = 1 AND role = 'admin'"))
        db.commit()
    db.rollback()


def test_order_immutability_triggers(db):
    """訂單金額與非狀態欄位、訂單明細與折扣建立後不可增刪改；DELETE orders 仍可級聯（BR-08）。"""
    clean_discounts(db, ("SEA-T", "seasonal", 0.1, None, None, None))
    db.add(CartItem(user_id=4, product_id=1, quantity=2))
    db.commit()
    o = svc.checkout(db, db.get(User, 4), "陳愛麗", "0912", "台北")
    db.commit()

    for sql in (
        "UPDATE orders SET subtotal = 0 WHERE order_id = :o",
        "UPDATE orders SET recipient_name = '他人' WHERE order_id = :o",
        "UPDATE order_item SET unit_price = 1 WHERE order_id = :o",
        "UPDATE order_discount SET amount = 0 WHERE order_id = :o",
        "INSERT INTO order_item (order_id, item_no, product_id, product_name, unit_price, quantity) "
        "VALUES (:o, 2, 2, 'x', 100, 1)",
        "DELETE FROM order_item WHERE order_id = :o",
        "INSERT INTO order_discount (order_id, discount_code, amount) VALUES (:o, 'SHP-0001', 100)",
        "DELETE FROM order_discount WHERE order_id = :o",
    ):
        with pytest.raises(DBAPIError, match="BR-08"):
            db.execute(text(sql), {"o": o.order_id})
        db.rollback()

    # 回歸測試：同一交易內先 UPDATE 訂單（即使值不變或合法推進狀態，都會產生新的資料列版本），
    # 再增刪明細或折扣紀錄，仍必須被拒絕（舊版以 orders.xmin 判斷時可被繞過）
    detail_sqls = (
        "INSERT INTO order_item (order_id, item_no, product_id, product_name, unit_price, quantity) "
        "VALUES (:o, 2, 2, 'x', 100, 1)",
        "DELETE FROM order_item WHERE order_id = :o",
        "INSERT INTO order_discount (order_id, discount_code, amount) VALUES (:o, 'SHP-0001', 100)",
        "DELETE FROM order_discount WHERE order_id = :o",
    )
    for prefix in ("UPDATE orders SET status = status WHERE order_id = :o",
                   "UPDATE orders SET status = 'processing' WHERE order_id = :o"):
        for sql in detail_sqls:
            set_actor(db, 2)
            db.execute(text(prefix), {"o": o.order_id})
            with pytest.raises(DBAPIError, match="BR-08"):
                db.execute(text(sql), {"o": o.order_id})
            db.rollback()
    assert db.execute(text("SELECT count(*) FROM order_item WHERE order_id = :o"), {"o": o.order_id}).scalar() == 1

    # DELETE orders 不受阻擋，會連帶刪除 order_item 與 order_discount
    db.execute(text("DELETE FROM orders WHERE order_id = :o"), {"o": o.order_id})
    db.commit()
    assert db.execute(text("SELECT count(*) FROM order_item WHERE order_id = :o"), {"o": o.order_id}).scalar() == 0
    assert db.execute(text("SELECT count(*) FROM order_discount WHERE order_id = :o"), {"o": o.order_id}).scalar() == 0


def test_return_insert_and_update_actor_checks(db):
    """退貨申請 INSERT 須由下單顧客本人（啟用中）操作；審核 UPDATE 須帶 app.user_id 且等於 processed_by（BR-21）。"""
    o = _processing_order(db)
    # 缺少 app.user_id
    with pytest.raises(DBAPIError, match="BR-21"):
        db.execute(text("INSERT INTO return_request (order_id, reason) VALUES (:o, 'x')"), {"o": o.order_id})
    db.rollback()
    # 非下單顧客（bob = 5）
    set_actor(db, 5)
    with pytest.raises(DBAPIError, match="BR-21"):
        db.execute(text("INSERT INTO return_request (order_id, reason) VALUES (:o, 'x')"), {"o": o.order_id})
    db.rollback()
    # 顧客被停用後不可申請退貨
    db.execute(text("UPDATE users SET is_active = false WHERE user_id = 4"))
    db.commit()
    set_actor(db, 4)
    with pytest.raises(DBAPIError, match="BR-21"):
        db.execute(text("INSERT INTO return_request (order_id, reason) VALUES (:o, 'x')"), {"o": o.order_id})
    db.rollback()

    db.execute(text("UPDATE users SET is_active = true WHERE user_id = 4"))
    db.commit()
    rr = svc.create_return(db, o, "ok", [(1, 1)])
    db.commit()

    # 審核缺少 app.user_id 或 processed_by 與操作者不一致
    with pytest.raises(DBAPIError, match="BR-21"):
        db.execute(text(
            "UPDATE return_request SET status='rejected', processed_by=2, "
            "processed_at=now(), reject_reason='no' WHERE return_id=:r"
        ), {"r": rr.return_id})
    db.rollback()
    set_actor(db, 2)
    with pytest.raises(DBAPIError, match="BR-21"):
        db.execute(text(
            "UPDATE return_request SET status='rejected', processed_by=3, "
            "processed_at=now(), reject_reason='no' WHERE return_id=:r"
        ), {"r": rr.return_id})
    db.rollback()


def test_product_discount_update_forbidden(db):
    """product_discount 禁止直接 UPDATE（避免繞過至少一項商品與重疊檢查，BR-16）。"""
    with pytest.raises(DBAPIError, match="BR-16"):
        db.execute(text("UPDATE product_discount SET product_id = 2 WHERE discount_code = 'EVT-0001'"))
    db.rollback()
    with pytest.raises(DBAPIError, match="BR-16"):
        db.execute(text("UPDATE product_discount SET discount_code = 'EVT-0002' WHERE discount_code = 'EVT-0001'"))
    db.rollback()


def test_concurrent_event_discount_overlap_serialized(db):
    """兩筆交易同時替同一商品加上期間重疊的特殊活動折扣，advisory lock 保證只有一筆成功（BR-13）。"""
    db.execute(text(
        "INSERT INTO discount (discount_code, discount_type, description, start_date, end_date, rate) VALUES "
        "('EVT-C1', 'special_event', 'c1', '2031-01-01', '2031-01-31', 0.1), "
        "('EVT-C2', 'special_event', 'c2', '2031-01-15', '2031-02-15', 0.2)"
    ))
    db.commit()

    def attach(code):
        def fn(s):
            s.execute(text("INSERT INTO product_discount (product_id, discount_code) VALUES (11, :c)"), {"c": code})
            return code
        return fn

    results = _run_parallel(attach("EVT-C1"), attach("EVT-C2"))
    assert sum(isinstance(r, str) for r in results) == 1
    assert sum(isinstance(r, DBAPIError) for r in results) == 1
    assert db.execute(text("SELECT count(*) FROM product_discount WHERE product_id = 11")).scalar() == 1


def test_concurrent_checkout_last_item_no_oversell(db):
    """兩位顧客同時搶購庫存為 1 的最後一件商品：只有一人成功，庫存變 0，僅產生一筆訂單（BR-06）。"""
    p = new_product(db, 200, stock=1)
    db.add_all([CartItem(user_id=4, product_id=p.product_id, quantity=1),
                CartItem(user_id=5, product_id=p.product_id, quantity=1)])
    db.commit()

    results = _run_parallel(
        lambda s: svc.checkout(s, s.get(User, 4), "陳愛麗", "0912", "台北").order_id,
        lambda s: svc.checkout(s, s.get(User, 5), "張寶博", "0922", "新北").order_id,
    )
    assert sum(isinstance(r, int) for r in results) == 1
    assert any(isinstance(r, HTTPException) and "BR-06" in r.detail for r in results)
    db.expire_all()
    assert db.get(Product, p.product_id).stock == 0
    assert db.execute(text("SELECT count(*) FROM orders")).scalar() == 1


def test_checkout_failure_rolls_back(client, alice_h, db):
    """結帳中途發生資料庫錯誤時整筆交易回滾：沒有產生訂單、購物車與庫存皆維持不變。"""
    db.add_all([CartItem(user_id=4, product_id=1, quantity=2),
                CartItem(user_id=4, product_id=2, quantity=1)])
    db.commit()
    s1, s2 = db.get(Product, 1).stock, db.get(Product, 2).stock

    # 在 product.stock 更新時觸發失敗（發生於 orders / order_item 寫入之後），驗證整筆 rollback
    db.execute(text("""
        CREATE OR REPLACE FUNCTION _test_fail_mid_checkout() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'BR-06：模擬結帳中途失敗';
        END $$ LANGUAGE plpgsql;
        CREATE TRIGGER _test_fail_trigger AFTER UPDATE OF stock ON product
            FOR EACH ROW EXECUTE FUNCTION _test_fail_mid_checkout();
    """))
    db.commit()

    r = client.post("/api/orders/", headers=alice_h, json={
        "recipient_name": "陳愛麗", "recipient_phone": "0912-345-678", "recipient_address": "台北市",
    })
    assert r.status_code == 409 and "模擬結帳中途失敗" in r.json()["detail"]

    db.expire_all()
    assert db.execute(text("SELECT count(*) FROM orders")).scalar() == 0
    assert db.execute(text("SELECT product_id, quantity FROM cart_item WHERE user_id = 4 ORDER BY product_id")).all() == [
        (1, 2), (2, 1),
    ]
    assert (db.get(Product, 1).stock, db.get(Product, 2).stock) == (s1, s2)
