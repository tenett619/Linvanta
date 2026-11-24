"""Read-only, aggregate API for the local Olist analytical snapshot."""

from datetime import date
from hashlib import sha256
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ..lineage import DataLineage, check, missing_months

DATABASE = Path(__file__).resolve().parents[2] / "data/olist/processed/olist_analytics.duckdb"
STATE = r"^[A-Z]{2}$"
SELLER_ID = r"^[0-9a-f]{32}$"
STATUS = r"^[a-z_]{1,24}$"

DELIVERY = """
    count(*) AS total_orders,
    count(*) FILTER (WHERE order_status = 'delivered') AS delivered_orders,
    count(on_time) AS eligible_orders,
    count(*) FILTER (WHERE on_time) AS on_time_orders,
    count(*) FILTER (WHERE delivery_eligibility = 'missing_or_invalid_delivery') AS excluded_delivery_timestamp,
    count(*) FILTER (WHERE delivery_eligibility = 'missing_or_invalid_purchase') AS excluded_purchase_timestamp,
    count(*) FILTER (WHERE delivery_eligibility = 'invalid_delivery_chronology') AS excluded_delivery_chronology,
    count(*) FILTER (WHERE on_time)::DOUBLE / nullif(count(on_time), 0) AS on_time_rate,
    avg(delivery_days) AS avg_delivery_days,
    avg(delay_days) AS avg_delay_days
"""
FREIGHT = """
    count(*) AS item_rows,
    sum(freight_value)::VARCHAR AS freight_brl,
    sum(price)::VARCHAR AS product_value_brl,
    count(*) FILTER (WHERE price IS NOT NULL AND freight_value IS NOT NULL) AS ratio_eligible_item_rows,
    sum(freight_value) FILTER (WHERE price IS NOT NULL AND freight_value IS NOT NULL)
        / nullif(sum(price) FILTER (WHERE price IS NOT NULL AND freight_value IS NOT NULL), 0)
        AS freight_to_product_value_ratio
"""


class Filters(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    customer_state: str | None = Field(default=None, pattern=STATE)
    seller_state: str | None = Field(default=None, pattern=STATE)
    order_status: str | None = Field(default=None, pattern=STATUS)
    seller_id: str | None = Field(default=None, pattern=SELLER_ID)


def read_database(path):
    try:
        import duckdb
    except ImportError:
        raise HTTPException(503, detail="Install the optional Olist analytics dependency.") from None
    if not path.is_file():
        raise HTTPException(503, detail="Olist analytics database is missing. Run the Olist ETL first.")
    try:
        with duckdb.connect(str(path), read_only=True, config={"threads": 2}) as connection:
            yield connection
    except duckdb.Error:
        raise HTTPException(503, detail="Olist analytics database is temporarily unavailable.") from None


def records(db, sql, params=()):
    result = db.execute(sql, params)
    columns = [column[0] for column in result.description]
    return [dict(zip(columns, row)) for row in result.fetchall()]


def scoped_query(db, filters):
    if filters.date_from and filters.date_to and filters.date_from > filters.date_to:
        raise HTTPException(422, detail="Start date must be on or before end date.")

    order_conditions, order_params = [], []
    item_conditions, item_params = [], []
    for value, column, predicate, known_values, conditions, params in (
        (filters.date_from, "o.purchase_at::DATE", ">=", None, order_conditions, order_params),
        (filters.date_to, "o.purchase_at::DATE", "<=", None, order_conditions, order_params),
        (filters.customer_state, "c.state", "=", "SELECT 1 FROM dim_customers WHERE state=?", order_conditions, order_params),
        (filters.order_status, "o.order_status", "=", "SELECT 1 FROM fact_orders WHERE order_status=?", order_conditions, order_params),
        (filters.seller_state, "s.state", "=", "SELECT 1 FROM dim_sellers WHERE state=?", item_conditions, item_params),
        (filters.seller_id, "i.seller_id", "=", None, item_conditions, item_params),
    ):
        if value is not None:
            if known_values and db.execute(known_values + " LIMIT 1", [value]).fetchone() is None:
                raise HTTPException(422, detail="Unknown state or order status.")
            conditions.append(f"{column} {predicate} ?")
            params.append(value)
    if item_conditions:
        order_conditions.append("EXISTS (SELECT 1 FROM matching_items m WHERE m.order_id = o.order_id)")
    order_where = " AND ".join(order_conditions) or "TRUE"
    item_where = " AND ".join(item_conditions) or "TRUE"
    return f"""
        WITH matching_items AS (
            SELECT i.order_id, i.seller_id, i.product_id, i.price, i.freight_value, s.state AS seller_state
            FROM fact_order_items i JOIN dim_sellers s USING (seller_id)
            WHERE {item_where}
        ), filtered_orders AS (
            SELECT o.order_id, o.order_status, o.purchase_at, o.delivery_eligibility, o.on_time,
                   o.delivery_days, o.delay_days, c.state AS customer_state
            FROM order_delivery o JOIN dim_customers c USING (customer_id)
            WHERE {order_where}
        ), filtered_items AS (
            SELECT i.*, o.purchase_at
            FROM matching_items i JOIN filtered_orders o USING (order_id)
        )
    """, [*item_params, *order_params]


def marketplace_lineage(db, database, *, count, unit, start=None, end=None, basis=None):
    files = db.execute("SELECT sha256 FROM source_files ORDER BY source_table").fetchall()
    build = sha256("".join(value for (value,) in files).encode()).hexdigest()[:16]
    return DataLineage(
        domain="olist", source="Olist Brazilian marketplace", dataset=database.name,
        classification="HISTORICAL", freshness="historical", currency="BRL", snapshot_id=f"olist-{build}",
        record_count=count, record_unit=unit, coverage_start=start, coverage_end=end, coverage_basis=basis,
    )


def olist_router(database=DATABASE):
    router = APIRouter(prefix="/api/olist", tags=["Olist analytics"])

    def connection():
        yield from read_database(database)

    Db = Annotated[object, Depends(connection)]
    Selected = Annotated[Filters, Depends()]

    # Resolve these local dependency aliases when declaring each route.
    @router.get("/overview")
    def overview(db: Db, filters: Selected):
        cte, params = scoped_query(db, filters)
        summary = records(db, cte + f"""SELECT {DELIVERY}, min(purchase_at)::DATE AS first_order,
            max(purchase_at)::DATE AS last_order, count(purchase_at) AS dated_orders,
            count(*) - count(DISTINCT order_id) AS repeated_orders FROM filtered_orders""", params)[0]
        start = summary.pop("first_order")
        end = summary.pop("last_order")
        dated = summary.pop("dated_orders")
        repeated = summary.pop("repeated_orders")
        months = records(db, cte + """
            SELECT strftime(purchase_at, '%Y-%m') AS month, count(*) AS orders
            FROM filtered_orders WHERE purchase_at IS NOT NULL GROUP BY 1 ORDER BY 1
        """, params)
        missing = missing_months([row["month"] for row in months], start, end)
        return {
            "lineage": marketplace_lineage(db, database, count=summary["total_orders"], unit="matching orders",
                                           start=start, end=end, basis="Observed purchase dates under current filters"),
            "data_quality": [
                check("missing_purchase_dates", "Orders missing a usable purchase timestamp", summary["total_orders"] - dated),
                check("duplicate_orders", "Repeated order IDs in the selected cohort", repeated),
                check("missing_months", "Months with no matching recorded orders within observed coverage", len(missing)),
                check("delivery_exclusions", "Delivered orders excluded from on-time calculations",
                      summary["delivered_orders"] - summary["eligible_orders"]),
            ],
            "order_months": months,
            "missing_months": missing,
            "order_statuses": records(db, cte + """
                SELECT order_status AS status, count(*) AS orders
                FROM filtered_orders GROUP BY 1 ORDER BY orders DESC, status
            """, params),
            "product_categories": records(db, cte + """
                SELECT coalesce(p.category_name_en, p.category_name) AS category,
                       count(*) AS item_rows, count(DISTINCT i.order_id) AS associated_orders
                FROM filtered_items i LEFT JOIN dim_products p USING (product_id)
                GROUP BY 1 ORDER BY item_rows DESC, category
            """, params),
            "delivery": summary,
            "freight": records(db, cte + f"SELECT {FREIGHT} FROM filtered_items", params)[0],
            "reviews": records(db, cte + """
                SELECT review_score, count(*) AS review_rows FROM fact_reviews
                JOIN filtered_orders USING (order_id) GROUP BY review_score ORDER BY review_score
            """, params),
        }

    @router.get("/delivery-performance")
    def delivery(db: Db, filters: Selected):
        cte, params = scoped_query(db, filters)
        summary = records(db, cte + f"SELECT {DELIVERY} FROM filtered_orders", params)[0]
        return {
            "lineage": marketplace_lineage(db, database, count=summary["total_orders"], unit="matching orders"),
            "summary": summary,
            "months": records(db, cte + f"""
                SELECT strftime(purchase_at, '%Y-%m') AS month, {DELIVERY}
                FROM filtered_orders WHERE purchase_at IS NOT NULL GROUP BY month ORDER BY month
            """, params),
        }

    @router.get("/freight")
    def freight(db: Db, filters: Selected):
        cte, params = scoped_query(db, filters)
        summary = records(db, cte + f"SELECT {FREIGHT} FROM filtered_items", params)[0]
        return {
            "lineage": marketplace_lineage(db, database, count=summary["item_rows"], unit="matching order item rows"),
            "summary": summary,
            "months": records(db, cte + f"""
                SELECT strftime(purchase_at, '%Y-%m') AS month, {FREIGHT}
                FROM filtered_items WHERE purchase_at IS NOT NULL GROUP BY month ORDER BY month
            """, params),
        }

    @router.get("/sellers")
    def sellers(db: Db, filters: Selected,
                limit: Annotated[int, Query(ge=1, le=100)] = 25,
                offset: Annotated[int, Query(ge=0, le=10000)] = 0):
        cte, params = scoped_query(db, filters)
        total = db.execute(cte + "SELECT count(DISTINCT seller_id) FROM filtered_items", params).fetchone()[0]
        return {
            "lineage": marketplace_lineage(db, database, count=total, unit="matching sellers"),
            "total": total,
            "limit": limit, "offset": offset,
            "items": records(db, cte + f"""
                SELECT seller_id, seller_state, {DELIVERY}
                FROM (SELECT DISTINCT seller_id, seller_state, order_id FROM filtered_items) i
                JOIN filtered_orders USING (order_id)
                GROUP BY seller_id, seller_state
                ORDER BY total_orders DESC, seller_id LIMIT ? OFFSET ?
            """, [*params, limit, offset]),
        }

    @router.get("/geography")
    def geography(db: Db, filters: Selected):
        cte, params = scoped_query(db, filters)
        customers = records(db, cte + f"""
                SELECT customer_state AS state, {DELIVERY}
                FROM filtered_orders GROUP BY state ORDER BY total_orders DESC, state
            """, params)
        return {
            "lineage": marketplace_lineage(
                db, database, count=sum(row["total_orders"] for row in customers), unit="matching orders",
            ),
            "customer_states": customers,
            "seller_states": records(db, cte + f"""
                SELECT seller_state AS state, {DELIVERY}
                FROM (SELECT DISTINCT seller_state, order_id FROM filtered_items) i
                JOIN filtered_orders USING (order_id) GROUP BY state ORDER BY total_orders DESC, state
            """, params),
        }

    @router.get("/filters")
    def filter_options(db: Db, seller_prefix: Annotated[str | None, Query(pattern=r"^[0-9a-f]{2,32}$")] = None,
                       seller_state: Annotated[str | None, Query(pattern=STATE)] = None):
        start, end = db.execute("SELECT min(purchase_at)::DATE, max(purchase_at)::DATE FROM fact_orders").fetchone()
        source_count = db.execute("SELECT coalesce(sum(rows), 0) FROM source_files").fetchone()[0]
        result = {
            "date_range": {"start": start, "end": end},
            "lineage": marketplace_lineage(db, database, count=source_count, unit="source rows",
                                           start=start, end=end, basis="Published order purchase dates"),
            "customer_states": [row[0] for row in db.execute(
                "SELECT DISTINCT state FROM dim_customers WHERE state IS NOT NULL ORDER BY state").fetchall()],
            "seller_states": [row[0] for row in db.execute(
                "SELECT DISTINCT state FROM dim_sellers WHERE state IS NOT NULL ORDER BY state").fetchall()],
            "order_statuses": [row[0] for row in db.execute(
                "SELECT DISTINCT order_status FROM fact_orders WHERE order_status IS NOT NULL ORDER BY order_status").fetchall()],
        }
        if seller_state and seller_state not in result["seller_states"]:
            raise HTTPException(422, detail="Unknown seller state.")
        result["sellers"] = records(db, """
            SELECT seller_id, state FROM dim_sellers
            WHERE starts_with(seller_id, ?) AND (? IS NULL OR state = ?)
            ORDER BY seller_id LIMIT 25
        """, [seller_prefix or "", seller_state, seller_state])
        return result

    return router
