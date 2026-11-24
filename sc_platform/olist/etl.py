"""Build and validate the independent Olist DuckDB snapshot."""

import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import duckdb

ROOT = Path(__file__).resolve().parents[2] / "data" / "olist"
SQL = Path(__file__).resolve().parent
SOURCE_TABLES = {
    "customers": "dim_customers",
    "geolocation": "source_geolocation",
    "order_items": "fact_order_items",
    "order_payments": "fact_payments",
    "order_reviews": "fact_reviews",
    "orders": "fact_orders",
    "products": "dim_products",
    "sellers": "dim_sellers",
    "product_category_name_translation": "dim_product_categories",
}
KEYS = {
    "dim_customers": "customer_id", "dim_sellers": "seller_id", "dim_products": "product_id",
    "dim_product_categories": "category_name", "dim_geolocation": "zip_prefix",
    "source_geolocation": "source_row", "fact_orders": "order_id",
    "fact_order_items": "order_id, order_item_id", "fact_payments": "order_id, payment_sequential",
    "fact_reviews": "review_id, order_id",
}
LINKS = (
    ("fact_orders", "dim_customers", "customer_id"),
    ("fact_order_items", "fact_orders", "order_id"),
    ("fact_order_items", "dim_products", "product_id"),
    ("fact_order_items", "dim_sellers", "seller_id"),
    ("fact_payments", "fact_orders", "order_id"),
    ("fact_reviews", "fact_orders", "order_id"),
)
TIMESTAMPS = {
    "orders": ("order_purchase_timestamp", "order_approved_at", "order_delivered_carrier_date",
               "order_delivered_customer_date", "order_estimated_delivery_date"),
    "order_items": ("shipping_limit_date",),
    "order_reviews": ("review_creation_date", "review_answer_timestamp"),
}


def records(db, query):
    result = db.execute(query)
    return [dict(zip((col[0] for col in result.description), row)) for row in result.fetchall()]


def extract(db, root, manifest):
    db.execute("""CREATE TABLE source_files (
        source_table VARCHAR PRIMARY KEY, processed_table VARCHAR, filename VARCHAR,
        sha256 VARCHAR, bytes BIGINT, rows BIGINT
    )""")
    missing = {}
    for source, target in SOURCE_TABLES.items():
        info = manifest["files"][source]
        path = root / "raw" / info["filename"]
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != info["sha256"] or path.stat().st_size != info["bytes"]:
            raise ValueError(f"Olist input does not match manifest: {path.name}")
        db.execute(f"""
            CREATE TEMP TABLE raw_{source} AS
            SELECT row_number() OVER () AS source_row, *
            FROM read_csv(?, header=true, all_varchar=true, parallel=false, delim=',',
                          quote='"', escape='"', nullstr='')
        """, [str(path)])
        count = db.execute(f"SELECT count(*) FROM raw_{source}").fetchone()[0]
        if count != info["rows"]:
            raise ValueError(f"Olist row count differs from manifest: {path.name}")
        db.execute("INSERT INTO source_files VALUES (?,?,?,?,?,?)",
                   [source, target, path.name, digest, info["bytes"], count])
        columns = [r[0] for r in db.execute(f"DESCRIBE raw_{source}").fetchall() if r[0] != "source_row"]
        counts = db.execute(
            f"SELECT {', '.join(f'count(*) - count({quote_identifier(c)})' for c in columns)} FROM raw_{source}"
        ).fetchone()
        missing[source] = dict(zip(columns, counts))
    return missing


def quote_identifier(name):
    return '"' + name.replace('"', '""') + '"'


def transform(db):
    db.execute("CREATE MACRO parse_timestamp(value) AS try_strptime(value, '%Y-%m-%d %H:%M:%S')")
    issues = [
        f"SELECT '{source}' AS source_table, source_row, '{column}' AS column_name "
        f"FROM raw_{source} WHERE {column} IS NOT NULL AND parse_timestamp({column}) IS NULL"
        for source, columns in TIMESTAMPS.items() for column in columns
    ]
    db.execute("CREATE TABLE invalid_timestamps AS " + " UNION ALL ".join(issues))
    db.execute((SQL / "model.sql").read_text())
    db.execute((SQL / "analytics.sql").read_text())


def validate(db):
    for table, columns in KEYS.items():
        db.execute(f"ALTER TABLE {table} ADD PRIMARY KEY ({columns})")
    for child, parent, key in LINKS:
        count = db.execute(f"""SELECT count(*) FROM {child} c
            WHERE NOT EXISTS (SELECT 1 FROM {parent} p WHERE p.{key} = c.{key})""").fetchone()[0]
        if count:
            raise ValueError(f"{count} missing or orphan references: {child}.{key} → {parent}.{key}")
    counts = []
    for source, target, raw_rows in db.execute(
        "SELECT source_table, processed_table, rows FROM source_files ORDER BY source_table"
    ).fetchall():
        rows = db.execute(f"SELECT count(*) FROM {target}").fetchone()[0]
        if raw_rows != rows:
            raise ValueError(f"Row count differs after transform: {target}")
        counts.append(dict(source=source, table=target, raw_rows=raw_rows, processed_rows=rows))
    geo = records(db, """SELECT count(*) AS zip_prefixes, sum(source_rows) AS represented_rows,
        sum(duplicate_observations) AS duplicate_observations,
        sum(distinct_observations - valid_coordinates) AS invalid_distinct_coordinates FROM dim_geolocation""")[0]
    source_geo_rows = next(row["raw_rows"] for row in counts if row["source"] == "geolocation")
    if geo["represented_rows"] != source_geo_rows:
        raise ValueError("Geolocation coverage differs after aggregation")
    return counts, geo


def summarize(db, counts, geo, missing):
    return {
        "counts": counts,
        "geolocation": geo,
        "missing_by_source_column": missing,
        "invalid_timestamps": records(db, """SELECT source_table, column_name, count(*) AS rows
            FROM invalid_timestamps GROUP BY ALL ORDER BY ALL"""),
        "chronology": records(db, "SELECT reason, count(*) AS rows FROM chronology_anomalies GROUP BY reason ORDER BY reason"),
        "payment_coverage": records(db, """SELECT
            count(*) FILTER (WHERE item_rows IS NULL) AS orders_without_items,
            count(*) FILTER (WHERE payment_rows IS NULL) AS orders_without_payments,
            count(difference_brl) AS comparable_orders,
            count(*) FILTER (WHERE abs(difference_brl) > 0.01) AS differences_over_one_cent,
            count(*) FILTER (WHERE difference_brl <> 0) AS exact_differences
            FROM order_payment_reconciliation""")[0],
        "review_coverage": records(db, """SELECT
            count(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM fact_reviews r WHERE r.order_id=o.order_id)) AS orders_without_reviews
            FROM fact_orders o""")[0],
        "review_repeated_id_rows": db.execute("SELECT count(*) - count(DISTINCT review_id) FROM fact_reviews").fetchone()[0],
        "lookup_gaps": records(db, """SELECT
            (SELECT count(*) FROM dim_products WHERE category_name IS NULL) AS products_without_category,
            (SELECT count(*) FROM dim_products WHERE category_name IS NOT NULL AND category_name_en IS NULL) AS products_without_translation,
            (SELECT count(*) FROM dim_customers c ANTI JOIN dim_geolocation g USING (zip_prefix)) AS customers_without_zip_lookup,
            (SELECT count(*) FROM dim_sellers s ANTI JOIN dim_geolocation g USING (zip_prefix)) AS sellers_without_zip_lookup""")[0],
        "kpis": records(db, "SELECT * FROM olist_kpis")[0],
        "review_scores": records(db, "SELECT * FROM review_score_distribution ORDER BY review_score"),
        "seller_count": db.execute("SELECT count(*) FROM seller_associated_performance").fetchone()[0],
        "seller_order_pairs": db.execute("SELECT sum(associated_orders) FROM seller_associated_performance").fetchone()[0],
    }


def build(root=ROOT):
    started = perf_counter()
    manifest = json.loads((root / "manifest.json").read_text())
    if set(manifest["files"]) != set(SOURCE_TABLES):
        raise ValueError("Expected the nine Olist source tables")
    output = root / "processed"
    output.mkdir(exist_ok=True)
    target = output / "olist_analytics.duckdb"
    with TemporaryDirectory(prefix=".build-", dir=output) as directory:
        database = Path(directory) / target.name
        with duckdb.connect(str(database)) as db:
            db.execute("SET threads=1")
            missing = extract(db, root, manifest)
            transform(db)
            counts, geo = validate(db)
            summary = summarize(db, counts, geo, missing)
            db.execute("CHECKPOINT")
        os.replace(database, target)
    result = {
        "schema_version": 1, "engine": f"DuckDB {duckdb.__version__}",
        "source": manifest["source"], "kaggle_version": manifest["kaggle_version"],
        "license": manifest["license"], "source_manifest": "../manifest.json",
        "source_files": manifest["files"], "database": target.name,
        "database_bytes": target.stat().st_size, "elapsed_seconds": round(perf_counter() - started, 3),
        **summary,
    }
    (output / "manifest.json").write_text(json.dumps(result, default=str, indent=2) + "\n")
    return result


if __name__ == "__main__":
    result = build()
    print(json.dumps({k: result[k] for k in ("database_bytes", "elapsed_seconds", "counts", "geolocation",
                                              "kpis", "payment_coverage", "review_scores", "chronology",
                                              "seller_count", "seller_order_pairs")}, default=str, indent=2))
