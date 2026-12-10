#!/bin/bash
# 重新產生 4.8 節的資料表截圖（需要已載入 sql/ 的 PostgreSQL 容器，預設名稱 fuwa-p3-db）
cd "$(dirname "$0")/.." || exit 1
C=${1:-fuwa-p3-db}; S=tools/shot.sh
$S $C img/db1_tables.png '\dt+'
$S $C img/db2_counts.png "WITH c(table_name, rows) AS (
  SELECT 'cart_item', count(*) FROM cart_item UNION ALL
  SELECT 'discount', count(*) FROM discount UNION ALL
  SELECT 'order_discount', count(*) FROM order_discount UNION ALL
  SELECT 'order_item', count(*) FROM order_item UNION ALL
  SELECT 'order_status_history', count(*) FROM order_status_history UNION ALL
  SELECT 'orders', count(*) FROM orders UNION ALL
  SELECT 'product', count(*) FROM product UNION ALL
  SELECT 'product_discount', count(*) FROM product_discount UNION ALL
  SELECT 'return_item', count(*) FROM return_item UNION ALL
  SELECT 'return_request', count(*) FROM return_request UNION ALL
  SELECT 'store', count(*) FROM store UNION ALL
  SELECT 'store_review', count(*) FROM store_review UNION ALL
  SELECT 'store_staff', count(*) FROM store_staff UNION ALL
  SELECT 'system_setting', count(*) FROM system_setting UNION ALL
  SELECT 'user_role', count(*) FROM user_role UNION ALL
  SELECT 'users', count(*) FROM users)
SELECT * FROM c UNION ALL SELECT '(total)', sum(rows) FROM c;"
$S $C img/db3_orders.png '\d orders'
$S $C img/db4_product_discount.png '\d product_discount'
$S $C img/db5_orders_data.png "SELECT order_id, user_id, status, subtotal, discount_total, tax, shipping_fee, total, paid_at::date
FROM orders ORDER BY order_id;"
$S $C img/db6_items.png "SELECT order_id, item_no, product_id, product_name, unit_price, quantity, event_discount
FROM order_item WHERE order_id IN (9, 10, 12) ORDER BY order_id, item_no;;SELECT * FROM order_status_history WHERE order_id = 7 ORDER BY seq_no;"
$S $C img/db7_returns.png "SELECT return_id, order_id, status, processed_by, refund_total, reject_reason FROM return_request ORDER BY return_id;;SELECT * FROM return_item ORDER BY return_id, item_no;"
$S $C img/db8_reject.png "UPDATE orders SET status = 'closed' WHERE order_id = 12;;INSERT INTO store_staff (user_id, store_id) VALUES (4, 1);;INSERT INTO product_discount (product_id, discount_code, start_date, end_date)
VALUES (9, 'EVT-0004', '2026-10-01', '2026-12-31');;INSERT INTO cart_item (user_id, product_id, quantity) VALUES (4, 1, 0);;SET app.user_id = '4';
INSERT INTO return_request (order_id, reason) VALUES (5, '再退一次');;UPDATE product SET store_id = 2 WHERE product_id = 1;"
$S $C img/db9_tests.png "BEGIN;
INSERT INTO orders (user_id, recipient_name, recipient_phone, recipient_address,
                    subtotal, discount_total, tax, shipping_fee, total, paid_at)
VALUES (6, '李可蘿', '0933-555-666', '高雄市左營區', 180, 0, 9, 100, 289, now());
ROLLBACK;;BEGIN;
SET LOCAL app.user_id = '7';
UPDATE orders SET status = 'shipping' WHERE order_id = 11;
ROLLBACK;;BEGIN;
UPDATE return_item SET return_qty = 99 WHERE return_id = 4 AND item_no = 1;
ROLLBACK;;BEGIN;
UPDATE orders SET total = 0 WHERE order_id = 1;
ROLLBACK;;BEGIN;
UPDATE orders SET status = status WHERE order_id = 1;
INSERT INTO order_item (order_id, item_no, product_id, product_name, unit_price, quantity, event_discount)
VALUES (1, 3, 2, '蝴蝶結髮飾', 150, 1, 0);
ROLLBACK;;BEGIN;
UPDATE users SET is_active = FALSE WHERE user_id IN (1, 3);
SET CONSTRAINTS ALL IMMEDIATE;
ROLLBACK;"
