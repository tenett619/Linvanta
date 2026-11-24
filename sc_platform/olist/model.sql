CREATE TABLE dim_customers AS SELECT
    customer_id, customer_unique_id, customer_zip_code_prefix AS zip_prefix,
    customer_city AS city, customer_state AS state, source_row
FROM raw_customers;

CREATE TABLE dim_sellers AS SELECT
    seller_id, seller_zip_code_prefix AS zip_prefix, seller_city AS city, seller_state AS state, source_row
FROM raw_sellers;

CREATE TABLE dim_product_categories AS SELECT
    product_category_name AS category_name, product_category_name_english AS category_name_en, source_row
FROM raw_product_category_name_translation;

CREATE TABLE dim_products AS SELECT
    p.product_id, p.product_category_name AS category_name, c.category_name_en,
    CAST(product_name_lenght AS INTEGER) AS name_length,
    CAST(product_description_lenght AS INTEGER) AS description_length,
    CAST(product_photos_qty AS INTEGER) AS photos_qty,
    CAST(product_weight_g AS DECIMAL(14, 3)) AS weight_g,
    CAST(product_length_cm AS DECIMAL(14, 3)) AS length_cm,
    CAST(product_height_cm AS DECIMAL(14, 3)) AS height_cm,
    CAST(product_width_cm AS DECIMAL(14, 3)) AS width_cm, p.source_row
FROM raw_products p LEFT JOIN dim_product_categories c ON p.product_category_name = c.category_name;

CREATE TABLE source_geolocation AS SELECT
    geolocation_zip_code_prefix AS zip_prefix, CAST(geolocation_lat AS DOUBLE) AS latitude,
    CAST(geolocation_lng AS DOUBLE) AS longitude, geolocation_city AS city, geolocation_state AS state, source_row
FROM raw_geolocation;

CREATE TABLE dim_geolocation AS
WITH observations AS (
    SELECT DISTINCT * EXCLUDE (source_row) FROM source_geolocation
), locations AS (
    SELECT zip_prefix, city, state, count(*) AS locality_observations
    FROM observations GROUP BY zip_prefix, city, state
    QUALIFY row_number() OVER (
        PARTITION BY zip_prefix ORDER BY count(*) DESC, state ASC NULLS LAST, city ASC NULLS LAST
    ) = 1
), points AS (
    SELECT zip_prefix, count(*) AS distinct_observations,
           count(*) FILTER (WHERE latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180) AS valid_coordinates,
           avg(latitude) FILTER (WHERE latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180) AS latitude,
           avg(longitude) FILTER (WHERE latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180) AS longitude
    FROM observations GROUP BY zip_prefix
), counts AS (
    SELECT zip_prefix, count(*) AS source_rows FROM source_geolocation GROUP BY zip_prefix
)
SELECT p.*, l.city, l.state, c.source_rows, c.source_rows - p.distinct_observations AS duplicate_observations
FROM points p JOIN locations l USING (zip_prefix) JOIN counts c USING (zip_prefix);

CREATE TABLE fact_orders AS SELECT
    order_id, customer_id, order_status,
    parse_timestamp(order_purchase_timestamp) AS purchase_at,
    parse_timestamp(order_approved_at) AS approved_at,
    parse_timestamp(order_delivered_carrier_date) AS carrier_at,
    parse_timestamp(order_delivered_customer_date) AS delivery_at,
    parse_timestamp(order_estimated_delivery_date) AS estimated_delivery_at,
    source_row
FROM raw_orders;

CREATE TABLE fact_order_items AS SELECT
    order_id, CAST(order_item_id AS INTEGER) AS order_item_id, product_id, seller_id,
    parse_timestamp(shipping_limit_date) AS shipping_limit_at,
    CAST(price AS DECIMAL(18, 2)) AS price,
    CAST(freight_value AS DECIMAL(18, 2)) AS freight_value, source_row
FROM raw_order_items;

CREATE TABLE fact_payments AS SELECT
    order_id, CAST(payment_sequential AS INTEGER) AS payment_sequential, payment_type,
    CAST(payment_installments AS INTEGER) AS payment_installments,
    CAST(payment_value AS DECIMAL(18, 2)) AS payment_value, source_row
FROM raw_order_payments;

CREATE TABLE fact_reviews AS SELECT
    review_id, order_id, CAST(review_score AS INTEGER) AS review_score,
    parse_timestamp(review_creation_date) AS created_at,
    parse_timestamp(review_answer_timestamp) AS answered_at, source_row
FROM raw_order_reviews;
