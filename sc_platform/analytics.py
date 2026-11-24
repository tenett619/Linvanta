from __future__ import annotations

import pandas as pd

TERMINAL_STATUSES = {"Completed", "Closed", "Cancelled", "Delivered"}


def prepare_orders(orders: pd.DataFrame) -> pd.DataFrame:
    df = orders.copy()
    if df.empty:
        for col in ["due_date", "order_date"]:
            df[col] = pd.to_datetime([], errors="coerce")
        df["is_open"] = pd.Series(dtype=bool)
        df["is_overdue"] = pd.Series(dtype=bool)
        df["unreceived_value_estimate"] = pd.Series(dtype=float)
        return df
    df["due_date"] = pd.to_datetime(df["due_date"], errors="coerce")
    df["order_date"] = pd.to_datetime(df["order_date"], errors="coerce")
    df["received_pct"] = pd.to_numeric(df["received_pct"], errors="coerce").fillna(0).clip(0, 100)
    df["grand_total"] = pd.to_numeric(df["grand_total"], errors="coerce").fillna(0)
    df["docstatus"] = pd.to_numeric(df["docstatus"], errors="coerce").fillna(0).astype(int)
    df["is_open"] = (
        (df["docstatus"] == 1)
        & (df["received_pct"] < 100)
        & (~df["status"].fillna("").isin(TERMINAL_STATUSES))
    )
    today = pd.Timestamp.today().normalize()
    df["is_overdue"] = df["is_open"] & df["due_date"].notna() & (df["due_date"] < today)
    # Proxy estimate only: assumes the received percentage is proportional to order value.
    df["unreceived_value_estimate"] = df["grand_total"] * (1 - df["received_pct"] / 100)
    return df


def build_supplier_summary(suppliers: pd.DataFrame, orders: pd.DataFrame) -> pd.DataFrame:
    s = suppliers.copy()
    o = prepare_orders(orders)
    if s.empty:
        return pd.DataFrame(columns=[
            "supplier_id", "supplier_name", "country", "orders", "open_orders",
            "overdue_open_orders", "overdue_rate", "open_value_estimate"
        ])
    if o.empty:
        s["orders"] = 0
        s["open_orders"] = 0
        s["overdue_open_orders"] = 0
        s["overdue_rate"] = 0.0
        s["open_value_estimate"] = 0.0
        return s
    grouped = o.groupby("supplier_id", dropna=False).agg(
        orders=("order_id", "count"),
        open_orders=("is_open", "sum"),
        overdue_open_orders=("is_overdue", "sum"),
        open_value_estimate=("unreceived_value_estimate", "sum"),
    ).reset_index()
    result = s.merge(grouped, on="supplier_id", how="left")
    for col in ["orders", "open_orders", "overdue_open_orders", "open_value_estimate"]:
        result[col] = result[col].fillna(0)
    result["overdue_rate"] = result.apply(
        lambda row: (row["overdue_open_orders"] / row["open_orders"] * 100)
        if row["open_orders"] else 0.0,
        axis=1,
    )
    return result.sort_values(["overdue_open_orders", "open_value_estimate"], ascending=False)


def dashboard_metrics(orders: pd.DataFrame) -> dict[str, float | int]:
    o = prepare_orders(orders)
    open_orders = o[o["is_open"]]
    overdue = o[o["is_overdue"]]
    return {
        "purchase_orders": int(len(o)),
        "open_orders": int(len(open_orders)),
        "overdue_orders": int(len(overdue)),
        "total_order_value": float(o["grand_total"].sum()) if not o.empty else 0.0,
        "open_value_estimate": float(open_orders["unreceived_value_estimate"].sum()) if not open_orders.empty else 0.0,
        "overdue_value_estimate": float(overdue["unreceived_value_estimate"].sum()) if not overdue.empty else 0.0,
    }
