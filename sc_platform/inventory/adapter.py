from pydantic import ValidationError

from .config import IntegrationError
from .records import Balance, InventorySnapshot, Item, ReorderPolicy, Warehouse

BIN_MEASURES = tuple(Balance.model_fields.keys() - {"document_id", "sku", "warehouse_id", "stock_uom"})


def required(row, field):
    value = row.get(field)
    if not isinstance(value, str) or not value.strip():
        raise IntegrationError("invalid_inventory_data")
    return value


def fetch_inventory(client, company: str) -> InventorySnapshot:
    try:
        return _fetch_inventory(client, company)
    except (ValidationError, KeyError, TypeError):
        raise IntegrationError("invalid_inventory_data") from None


def _fetch_inventory(client, company):
    currency = required(client.document("Company", company), "default_currency")
    groups = {
        row["name"]: required(row, "item_group_name")
        for row in client.list("Item Group", ["name", "item_group_name"])
    }
    warehouses = {}
    for row in client.list("Warehouse", [
        "name", "warehouse_name", "company", "parent_warehouse", "is_group",
        "disabled", "is_rejected_warehouse", "warehouse_type",
    ], {"company": company}):
        warehouse = Warehouse(
            document_id=row["name"], name=required(row, "warehouse_name"), company=row["company"],
            parent_id=row.get("parent_warehouse") or None, is_group=row["is_group"],
            disabled=row["disabled"], is_rejected=row["is_rejected_warehouse"],
            warehouse_type=row.get("warehouse_type") or None,
        )
        if warehouse.company != company:
            raise IntegrationError("company_scope")
        warehouses[warehouse.document_id] = warehouse

    items = {}
    policies = []
    policy_ids = set()
    for row in client.list("Item", ["name"], {"is_stock_item": 1}):
        document = client.document("Item", row["name"])
        if document["restrict_to_companies"]:
            if not any(entry["company"] == company for entry in document["allowed_companies"]):
                continue
        if document["is_stock_item"] != 1:
            raise IntegrationError("invalid_inventory_data")
        item = Item(
            document_id=row["name"], sku=required(document, "item_code"),
            product=required(document, "item_name"), category_id=required(document, "item_group"),
            category=groups[document["item_group"]], stock_uom=required(document, "stock_uom"),
            safety_stock=document.get("safety_stock"), disabled=document["disabled"],
        )
        if item.sku in items:
            raise IntegrationError("duplicate_inventory_key")
        items[item.sku] = item
        reorder_levels = document.get("reorder_levels")
        if not isinstance(reorder_levels, list):
            raise IntegrationError("invalid_inventory_data")
        for rule in reorder_levels:
            destination = required(rule, "warehouse")
            if destination not in warehouses:
                # Item policies can include warehouses from other companies.
                continue
            group = rule.get("warehouse_group") or None
            if group and (group not in warehouses or not warehouses[group].is_group):
                raise IntegrationError("invalid_reorder_scope")
            policy = ReorderPolicy(
                document_id=required(rule, "name"), sku=item.sku, warehouse_id=destination,
                warehouse_group_id=group, reorder_point=rule.get("warehouse_reorder_level"),
                reorder_qty=rule.get("warehouse_reorder_qty"),
                material_request_type=rule.get("material_request_type") or None,
            )
            if policy.document_id in policy_ids:
                raise IntegrationError("duplicate_inventory_key")
            policy_ids.add(policy.document_id)
            policies.append(policy)

    balances = []
    balance_keys = set()
    for row in client.list("Bin", [
        "name", "item_code", "warehouse", "stock_uom", "company", *sorted(BIN_MEASURES),
    ], {"company": company}):
        if row["company"] != company:
            raise IntegrationError("company_scope")
        sku, warehouse_id = row["item_code"], row["warehouse"]
        stock_uom = required(row, "stock_uom")
        if warehouses[warehouse_id].is_group or stock_uom != items[sku].stock_uom:
            raise IntegrationError("invalid_inventory_data")
        key = (sku, warehouse_id)
        if key in balance_keys:
            raise IntegrationError("duplicate_inventory_key")
        balance_keys.add(key)
        balances.append(Balance(
            document_id=row["name"], sku=sku, warehouse_id=warehouse_id, stock_uom=stock_uom,
            **{field: row.get(field) for field in BIN_MEASURES},
        ))
    return InventorySnapshot(
        currency=currency, items=list(items.values()), warehouses=list(warehouses.values()),
        balances=balances, policies=policies,
    )
