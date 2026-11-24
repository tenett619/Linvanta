# Olist data quality report

Kaggle version 2 contains **1,550,922 data rows** across **9 original CSVs**. Extracted size is **126,186,995 bytes**.
Counts exclude headers. Missing means an empty CSV field. Logical types were inferred while reading the original files as text. Excess duplicates count rows after the first.

## Table inventory

| Table | Rows | Columns | Missing cells | Rows with missing values | Exact duplicate rows (excess) |
| --- | --- | --- | --- | --- | --- |
| customers | 99441 | 5 | 0 | 0 | 0 |
| geolocation | 1000163 | 5 | 0 | 0 | 261831 |
| order_items | 112650 | 7 | 0 | 0 | 0 |
| order_payments | 103886 | 5 | 0 | 0 | 0 |
| order_reviews | 99224 | 7 | 145903 | 89385 | 0 |
| orders | 99441 | 8 | 4908 | 2980 | 0 |
| products | 32951 | 9 | 2448 | 611 | 0 |
| sellers | 3095 | 4 | 0 | 0 | 0 |
| product_category_name_translation | 71 | 2 | 0 | 0 | 0 |

## Key checks

| Table | Key tested | Missing key rows | Repeated key groups | Duplicate rows (excess) |
| --- | --- | --- | --- | --- |
| customers | customer_id | 0 | 0 | 0 |
| geolocation | geolocation_zip_code_prefix | 0 | 17972 | 981148 |
| order_items | order_id + order_item_id | 0 | 0 | 0 |
| order_payments | order_id + payment_sequential | 0 | 0 | 0 |
| order_reviews | review_id | 0 | 789 | 814 |
| orders | order_id | 0 | 0 | 0 |
| products | product_id | 0 | 0 | 0 |
| sellers | seller_id | 0 | 0 | 0 |
| product_category_name_translation | product_category_name | 0 | 0 | 0 |

Geolocation ZIP prefixes are lookup groups and the raw geolocation table has no declared unique row key. Review IDs repeat. The (review_id, order_id) pair has 0 excess duplicates. The customer_id field joins orders to customers. customer_unique_id identifies customers across orders.

## Relationships and orphan records

| Child field | Parent field | Check | Missing child values | Unmatched rows | Distinct unmatched values |
| --- | --- | --- | --- | --- | --- |
| orders.customer_id | customers.customer_id | foreign key | 0 | 0 | 0 |
| order_items.order_id | orders.order_id | foreign key | 0 | 0 | 0 |
| order_items.product_id | products.product_id | foreign key | 0 | 0 | 0 |
| order_items.seller_id | sellers.seller_id | foreign key | 0 | 0 | 0 |
| order_payments.order_id | orders.order_id | foreign key | 0 | 0 | 0 |
| order_reviews.order_id | orders.order_id | foreign key | 0 | 0 | 0 |
| products.product_category_name | product_category_name_translation.product_category_name | translation coverage | 610 | 13 | 2 |
| customers.customer_zip_code_prefix | geolocation.geolocation_zip_code_prefix | ZIP coverage | 0 | 278 | 157 |
| sellers.seller_zip_code_prefix | geolocation.geolocation_zip_code_prefix | ZIP coverage | 0 | 7 | 7 |

Resolve multiple geolocation rows per ZIP prefix before a row-preserving join. Translation and ZIP lookup gaps are tracked separately from core foreign keys.

## Parent coverage

| Check | Rows |
| --- | --- |
| orders without order_items | 775 |
| orders without order_payments | 1 |
| orders without order_reviews | 768 |
| delivered orders without customer delivery timestamp | 8 |

## Timestamp validity

| Field | Missing | Invalid nonblank | Earliest | Latest |
| --- | --- | --- | --- | --- |
| order_items.shipping_limit_date | 0 | 0 | 2016-09-19 00:15:34 | 2020-04-09 22:35:08 |
| order_reviews.review_creation_date | 0 | 0 | 2016-10-02 00:00:00 | 2018-08-31 00:00:00 |
| order_reviews.review_answer_timestamp | 0 | 0 | 2016-10-07 18:32:28 | 2018-10-29 12:27:35 |
| orders.order_purchase_timestamp | 0 | 0 | 2016-09-04 21:15:19 | 2018-10-17 17:30:18 |
| orders.order_approved_at | 160 | 0 | 2016-09-15 12:16:38 | 2018-09-03 17:40:06 |
| orders.order_delivered_carrier_date | 1783 | 0 | 2016-10-08 10:34:01 | 2018-09-11 19:48:28 |
| orders.order_delivered_customer_date | 2965 | 0 | 2016-10-11 13:46:32 | 2018-10-17 13:22:46 |
| orders.order_estimated_delivery_date | 0 | 0 | 2016-09-30 00:00:00 | 2018-11-12 00:00:00 |

Timestamps were parsed as YYYY-MM-DD HH:MM:SS without assigning a timezone. Missing values were excluded from parsing failures and chronology comparisons.

## Chronology checks

| Check | Violations |
| --- | --- |
| orders.order_approved_at earlier than order_purchase_timestamp | 0 |
| orders.order_delivered_carrier_date earlier than order_purchase_timestamp | 166 |
| orders.order_delivered_customer_date earlier than order_purchase_timestamp | 0 |
| orders.order_estimated_delivery_date earlier than order_purchase_timestamp | 0 |
| orders.order_delivered_carrier_date earlier than order_approved_at | 1359 |
| orders.order_delivered_customer_date earlier than order_delivered_carrier_date | 23 |
| review answer earlier than review creation | 0 |
| order item shipping limit earlier than associated purchase | 0 |

A delivery after its estimated date is a performance outcome. The checks above cover unexpected event orderings.

## All columns and logical types

| Table | Column | Logical type | Missing | Invalid nonblank typed values |
| --- | --- | --- | --- | --- |
| customers | customer_id | identifier (string) | 0 | 0 |
| customers | customer_unique_id | identifier (string) | 0 | 0 |
| customers | customer_zip_code_prefix | ZIP prefix (string) | 0 | 0 |
| customers | customer_city | text | 0 | 0 |
| customers | customer_state | text | 0 | 0 |
| geolocation | geolocation_zip_code_prefix | ZIP prefix (string) | 0 | 0 |
| geolocation | geolocation_lat | decimal | 0 | 0 |
| geolocation | geolocation_lng | decimal | 0 | 0 |
| geolocation | geolocation_city | text | 0 | 0 |
| geolocation | geolocation_state | text | 0 | 0 |
| order_items | order_id | identifier (string) | 0 | 0 |
| order_items | order_item_id | integer | 0 | 0 |
| order_items | product_id | identifier (string) | 0 | 0 |
| order_items | seller_id | identifier (string) | 0 | 0 |
| order_items | shipping_limit_date | timestamp (no timezone) | 0 | 0 |
| order_items | price | decimal | 0 | 0 |
| order_items | freight_value | decimal | 0 | 0 |
| order_payments | order_id | identifier (string) | 0 | 0 |
| order_payments | payment_sequential | integer | 0 | 0 |
| order_payments | payment_type | text | 0 | 0 |
| order_payments | payment_installments | integer | 0 | 0 |
| order_payments | payment_value | decimal | 0 | 0 |
| order_reviews | review_id | identifier (string) | 0 | 0 |
| order_reviews | order_id | identifier (string) | 0 | 0 |
| order_reviews | review_score | integer | 0 | 0 |
| order_reviews | review_comment_title | text | 87656 | 0 |
| order_reviews | review_comment_message | text | 58247 | 0 |
| order_reviews | review_creation_date | timestamp (no timezone) | 0 | 0 |
| order_reviews | review_answer_timestamp | timestamp (no timezone) | 0 | 0 |
| orders | order_id | identifier (string) | 0 | 0 |
| orders | customer_id | identifier (string) | 0 | 0 |
| orders | order_status | text | 0 | 0 |
| orders | order_purchase_timestamp | timestamp (no timezone) | 0 | 0 |
| orders | order_approved_at | timestamp (no timezone) | 160 | 0 |
| orders | order_delivered_carrier_date | timestamp (no timezone) | 1783 | 0 |
| orders | order_delivered_customer_date | timestamp (no timezone) | 2965 | 0 |
| orders | order_estimated_delivery_date | timestamp (no timezone) | 0 | 0 |
| products | product_id | identifier (string) | 0 | 0 |
| products | product_category_name | text | 610 | 0 |
| products | product_name_lenght | integer | 610 | 0 |
| products | product_description_lenght | integer | 610 | 0 |
| products | product_photos_qty | integer | 610 | 0 |
| products | product_weight_g | integer | 2 | 0 |
| products | product_length_cm | integer | 2 | 0 |
| products | product_height_cm | integer | 2 | 0 |
| products | product_width_cm | integer | 2 | 0 |
| sellers | seller_id | identifier (string) | 0 | 0 |
| sellers | seller_zip_code_prefix | ZIP prefix (string) | 0 | 0 |
| sellers | seller_city | text | 0 | 0 |
| sellers | seller_state | text | 0 | 0 |
| product_category_name_translation | product_category_name | text | 0 | 0 |
| product_category_name_translation | product_category_name_english | text | 0 | 0 |

Source and license are recorded in [README.md](../README.md).
