from __future__ import annotations

import json
import os
from datetime import date, timedelta
from typing import Any
from urllib.parse import urljoin

import pandas as pd
import requests


ORDER_COLUMNS = [
    "order_id", "supplier_id", "supplier_name", "order_date", "due_date",
    "status", "grand_total", "received_pct", "docstatus"
]
SUPPLIER_COLUMNS = ["supplier_id", "supplier_name", "country", "supplier_group", "disabled"]


class ERPNextClient:
    """Small read-only client for Frappe/ERPNext REST resources."""

    def __init__(self, base_url: str, api_key: str, api_secret: str, timeout: int = 20):
        self.base_url = base_url.rstrip("/") + "/"
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"token {api_key}:{api_secret}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        })

    def list_resource(self, doctype: str, fields: list[str], limit: int = 500) -> list[dict[str, Any]]:
        endpoint = urljoin(self.base_url, f"api/resource/{doctype}")
        params = {
            "fields": json.dumps(fields),
            "limit_page_length": limit,
            "order_by": "modified desc",
        }
        response = self.session.get(endpoint, params=params, timeout=self.timeout)
        response.raise_for_status()
        payload = response.json()
        return payload.get("data", [])

    def fetch_supply_chain_data(self) -> tuple[pd.DataFrame, pd.DataFrame]:
        supplier_fields = ["name", "supplier_name", "country", "supplier_group", "disabled"]
        order_fields = [
            "name", "supplier", "supplier_name", "transaction_date", "schedule_date",
            "status", "grand_total", "per_received", "docstatus"
        ]
        suppliers_raw = self.list_resource("Supplier", supplier_fields)
        orders_raw = self.list_resource("Purchase Order", order_fields)
        return normalize_suppliers(suppliers_raw), normalize_orders(orders_raw)


def normalize_suppliers(rows: list[dict[str, Any]]) -> pd.DataFrame:
    normalized = []
    for row in rows:
        normalized.append({
            "supplier_id": row.get("name", ""),
            "supplier_name": row.get("supplier_name") or row.get("name", "Unknown supplier"),
            "country": row.get("country") or "—",
            "supplier_group": row.get("supplier_group") or "—",
            "disabled": bool(row.get("disabled", 0)),
        })
    return pd.DataFrame(normalized, columns=SUPPLIER_COLUMNS)


def normalize_orders(rows: list[dict[str, Any]]) -> pd.DataFrame:
    normalized = []
    for row in rows:
        normalized.append({
            "order_id": row.get("name", ""),
            "supplier_id": row.get("supplier", ""),
            "supplier_name": row.get("supplier_name") or row.get("supplier", "Unknown supplier"),
            "order_date": row.get("transaction_date"),
            "due_date": row.get("schedule_date"),
            "status": row.get("status") or "Unknown",
            "grand_total": _to_float(row.get("grand_total")),
            "received_pct": _to_float(row.get("per_received")),
            "docstatus": int(_to_float(row.get("docstatus"))),
        })
    return pd.DataFrame(normalized, columns=ORDER_COLUMNS)


def _to_float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def load_demo_data() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Generate stable sample suppliers and purchase orders with dates relative to today."""
    suppliers = [
        ("SUP-001", "Northstar Components", "China", "Electronics"),
        ("SUP-002", "Apex Metals", "China", "Metals"),
        ("SUP-003", "Vector Plastics", "Vietnam", "Plastics"),
        ("SUP-004", "Summit Industrial", "Germany", "Industrial"),
        ("SUP-005", "BlueRiver Logistics", "China", "Logistics"),
        ("SUP-006", "Orion Batteries", "South Korea", "Electronics"),
        ("SUP-007", "Pioneer Fasteners", "Taiwan", "Fasteners"),
        ("SUP-008", "Atlas Packaging", "China", "Packaging"),
    ]
    supplier_df = pd.DataFrame([
        {"supplier_id": sid, "supplier_name": name, "country": country,
         "supplier_group": group, "disabled": False}
        for sid, name, country, group in suppliers
    ], columns=SUPPLIER_COLUMNS)

    today = date.today()
    # (supplier index, days to due date, received %, order value)
    patterns = [
        (0, -18, 0, 68000), (1, -12, 25, 52000), (2, -7, 50, 44000),
        (3, -4, 0, 91000), (4, -2, 75, 28000), (5, 2, 0, 76000),
        (6, 5, 0, 35000), (7, 9, 0, 22000), (0, 14, 0, 48000),
        (1, 20, 100, 39000), (2, -25, 100, 61000), (3, -15, 100, 57000),
        (4, -9, 100, 31000), (5, -3, 100, 83000), (6, 7, 100, 19000),
        (7, 12, 50, 26000), (0, -1, 40, 74000), (1, 3, 0, 43000),
        (2, 18, 0, 56000), (3, -30, 100, 68000), (4, 22, 0, 24000),
        (5, -6, 60, 99000), (6, -11, 0, 32000), (7, -5, 100, 18000),
    ]
    orders = []
    for i, (supplier_idx, due_offset, received_pct, value) in enumerate(patterns, start=1):
        due = today + timedelta(days=due_offset)
        order_date = due - timedelta(days=30 + (i % 8) * 3)
        if received_pct >= 100:
            status = "Completed"
        elif received_pct > 0:
            status = "To Receive and Bill"
        else:
            status = "To Receive and Bill"
        sid, sname, *_ = suppliers[supplier_idx]
        orders.append({
            "order_id": f"PO-DEMO-{i:04d}",
            "supplier_id": sid,
            "supplier_name": sname,
            "order_date": order_date.isoformat(),
            "due_date": due.isoformat(),
            "status": status,
            "grand_total": float(value),
            "received_pct": float(received_pct),
            "docstatus": 1,
        })
    return supplier_df, pd.DataFrame(orders, columns=ORDER_COLUMNS)


def load_erpnext_data() -> tuple[pd.DataFrame, pd.DataFrame]:
    base_url = os.getenv("ERPNEXT_BASE_URL", "").strip()
    api_key = os.getenv("ERPNEXT_API_KEY", "").strip()
    api_secret = os.getenv("ERPNEXT_API_SECRET", "").strip()
    if not all([base_url, api_key, api_secret]):
        raise ValueError("请先在 .env 中填写 ERPNEXT_BASE_URL、ERPNEXT_API_KEY 和 ERPNEXT_API_SECRET。")
    timeout = int(os.getenv("REQUEST_TIMEOUT_SECONDS", "20"))
    client = ERPNextClient(base_url, api_key, api_secret, timeout=timeout)
    return client.fetch_supply_chain_data()
