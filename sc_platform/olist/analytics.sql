CREATE VIEW order_delivery AS
WITH checked AS (
    SELECT *,
        CASE WHEN order_status IS DISTINCT FROM 'delivered' THEN 'not_delivered'
             WHEN delivery_at IS NULL OR estimated_delivery_at IS NULL THEN 'missing_or_invalid_delivery'
             WHEN purchase_at IS NULL THEN 'missing_or_invalid_purchase'
             WHEN delivery_at < purchase_at OR estimated_delivery_at::DATE < purchase_at::DATE
                 THEN 'invalid_delivery_chronology'
             ELSE 'eligible' END AS delivery_eligibility
    FROM fact_orders
)
SELECT *,
    CASE WHEN delivery_eligibility = 'eligible'
        THEN delivery_at::DATE <= estimated_delivery_at::DATE END AS on_time,
    CASE WHEN delivery_eligibility = 'eligible'
        THEN epoch(delivery_at - purchase_at) / 86400 END AS delivery_days,
    CASE WHEN delivery_eligibility = 'eligible'
        THEN greatest(date_diff('day', estimated_delivery_at::DATE, delivery_at::DATE), 0) END AS delay_days
FROM checked;

CREATE VIEW order_item_totals AS
SELECT order_id, count(*) AS item_rows, sum(price) AS product_value_brl, sum(freight_value) AS freight_brl,
       count(*) FILTER (WHERE price IS NULL OR freight_value IS NULL) AS incomplete_item_rows
FROM fact_order_items GROUP BY order_id;

CREATE VIEW order_payment_totals AS
SELECT order_id, count(*) AS payment_rows, sum(payment_value) AS paid_brl,
       count(*) FILTER (WHERE payment_value IS NULL) AS incomplete_payment_rows
FROM fact_payments GROUP BY order_id;

CREATE VIEW order_payment_reconciliation AS
SELECT o.order_id, o.order_status, i.item_rows, p.payment_rows,
       i.product_value_brl, i.freight_brl, p.paid_brl,
       CASE WHEN i.item_rows IS NULL OR p.payment_rows IS NULL
                 OR i.incomplete_item_rows > 0 OR p.incomplete_payment_rows > 0 THEN NULL
            ELSE p.paid_brl - i.product_value_brl - i.freight_brl END AS difference_brl
FROM fact_orders o
LEFT JOIN order_item_totals i USING (order_id)
LEFT JOIN order_payment_totals p USING (order_id);

CREATE VIEW seller_associated_performance AS
WITH seller_orders AS (
    SELECT DISTINCT seller_id, order_id FROM fact_order_items
)
SELECT seller_id, count(*) AS associated_orders,
       count(*) FILTER (WHERE order_status = 'delivered') AS associated_delivered_orders,
       count(on_time) AS eligible_orders,
       count(*) FILTER (WHERE on_time) AS on_time_orders,
       count(*) FILTER (WHERE on_time)::DOUBLE / nullif(count(on_time), 0) AS on_time_rate,
       avg(delivery_days) AS avg_delivery_days,
       avg(delay_days) AS avg_delay_days
FROM seller_orders JOIN order_delivery USING (order_id)
GROUP BY seller_id;

CREATE VIEW review_score_distribution AS
SELECT review_score, count(*) AS review_rows FROM fact_reviews GROUP BY review_score;

CREATE VIEW olist_kpis AS
WITH delivery AS (
    SELECT count(*) AS total_orders,
           count(*) FILTER (WHERE order_status = 'delivered') AS delivered_orders,
           count(on_time) AS on_time_eligible_orders,
           count(*) FILTER (WHERE on_time) AS on_time_orders,
           count(*) FILTER (WHERE delivery_eligibility = 'missing_or_invalid_delivery') AS excluded_delivery_timestamp,
           count(*) FILTER (WHERE delivery_eligibility = 'missing_or_invalid_purchase') AS excluded_purchase_timestamp,
           count(*) FILTER (WHERE delivery_eligibility = 'invalid_delivery_chronology') AS excluded_delivery_chronology,
           count(*) FILTER (WHERE on_time)::DOUBLE / nullif(count(on_time), 0) AS on_time_rate,
           avg(delivery_days) AS avg_delivery_days,
           avg(delay_days) AS avg_delay_days
    FROM order_delivery
), item_values AS (
    SELECT sum(freight_value) AS freight_cost_brl, sum(price) AS product_value_brl,
           count(*) FILTER (WHERE price IS NOT NULL AND freight_value IS NOT NULL) AS ratio_eligible_item_rows,
           sum(freight_value) FILTER (WHERE price IS NOT NULL AND freight_value IS NOT NULL)
               / nullif(sum(price) FILTER (WHERE price IS NOT NULL AND freight_value IS NOT NULL), 0)
               AS freight_to_product_value_ratio
    FROM fact_order_items
)
SELECT * FROM delivery CROSS JOIN item_values;

CREATE VIEW chronology_anomalies AS
SELECT 'order' AS record_type, order_id AS record_id, source_row, reason
FROM fact_orders
CROSS JOIN LATERAL (VALUES
    ('approval_before_purchase', approved_at < purchase_at),
    ('carrier_before_purchase', carrier_at < purchase_at),
    ('delivery_before_purchase', delivery_at < purchase_at),
    ('estimate_date_before_purchase_date', estimated_delivery_at::DATE < purchase_at::DATE),
    ('carrier_before_approval', carrier_at < approved_at),
    ('delivery_before_carrier', delivery_at < carrier_at)
) AS checks(reason, failed) WHERE failed
UNION ALL
SELECT 'item', i.order_id, i.source_row, 'shipping_limit_before_purchase'
FROM fact_order_items i JOIN fact_orders o USING (order_id) WHERE i.shipping_limit_at < o.purchase_at
UNION ALL
SELECT 'review', order_id, source_row, 'review_answer_before_creation'
FROM fact_reviews WHERE answered_at < created_at;
