-- V1：各商店每日銷售報表（RSS-F-001、BR-23）
-- 每筆訂單的總額依各商店商品「扣除特殊活動折扣後的金額」比例分攤，最後一間商店吸收尾差；
-- 不計 cancelled、returned 的訂單；部分退貨從該商店扣除退款金額。
CREATE VIEW v_store_daily_sales AS
WITH line AS (
    SELECT oi.order_id, p.store_id,
           oi.unit_price * oi.quantity - oi.event_discount AS net
    FROM order_item oi
    JOIN product p ON p.product_id = oi.product_id
), share_base AS (
    SELECT l.order_id, l.store_id, o.paid_at::date AS sales_date, o.total,
           SUM(l.net) AS store_net,
           SUM(SUM(l.net)) OVER (PARTITION BY l.order_id) AS order_net,
           ROW_NUMBER() OVER (PARTITION BY l.order_id ORDER BY l.store_id) AS rn,
           COUNT(*) OVER (PARTITION BY l.order_id) AS store_cnt
    FROM line l
    JOIN v_orders o ON o.order_id = l.order_id
    WHERE o.status NOT IN ('cancelled', 'returned')
    GROUP BY l.order_id, l.store_id, o.paid_at::date, o.total
), share_raw AS (
    SELECT order_id, store_id, sales_date, total, order_net, rn, store_cnt,
           CASE WHEN order_net > 0
                THEN ROUND(total * store_net / order_net)
                ELSE 0 END AS raw_share
    FROM share_base
), share AS (
    SELECT order_id, store_id, sales_date,
           CASE WHEN order_net <= 0 THEN 0
                WHEN rn = store_cnt THEN total - COALESCE(SUM(raw_share) OVER (
                    PARTITION BY order_id ORDER BY store_id
                    ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0)
                ELSE raw_share END AS alloc_total
    FROM share_raw
), refund AS (
    SELECT ri.order_id, p.store_id, SUM(ri.refund_amount) AS amount
    FROM return_item ri
    JOIN return_request rr ON rr.order_id = ri.order_id AND rr.status = 'approved'
    JOIN order_item oi ON oi.order_id = ri.order_id AND oi.item_no = ri.item_no
    JOIN product p ON p.product_id = oi.product_id
    GROUP BY ri.order_id, p.store_id
)
SELECT sh.sales_date,
       s.store_id,
       s.name AS store_name,
       COUNT(*) AS order_count,
       SUM(sh.alloc_total - COALESCE(r.amount, 0)) AS sales_total
FROM share sh
JOIN store s ON s.store_id = sh.store_id
LEFT JOIN refund r ON r.order_id = sh.order_id AND r.store_id = sh.store_id
GROUP BY sh.sales_date, s.store_id, s.name;

SELECT * FROM v_store_daily_sales ORDER BY sales_date DESC, sales_total DESC;
