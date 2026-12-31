"""
inventory_service.py
Business logic for inventory CRUD, sitting on top of the JSON store.
Also logs every stock change to transactions.json so the anomaly
detector has a movement history to analyze.
"""

from utils.json_store import read_json, write_json, next_id, now_iso, append_record

INVENTORY_FILE = "inventory.json"
TRANSACTIONS_FILE = "transactions.json"


def get_all_items():
    return read_json(INVENTORY_FILE, default=[])


def get_item(item_id):
    items = get_all_items()
    return next((i for i in items if i["id"] == item_id), None)


def get_item_by_sku(sku):
    items = get_all_items()
    return next((i for i in items if i["sku"] == sku), None)


def create_item(payload):
    items = get_all_items()
    item = {
        "id": next_id(items),
        "sku": payload["sku"],
        "name": payload["name"],
        "category": payload.get("category", "Uncategorized"),
        "current_stock": int(payload.get("current_stock", 0)),
        "reorder_point": int(payload.get("reorder_point", 10)),
        "reorder_quantity": int(payload.get("reorder_quantity", 20)),
        "unit_cost": float(payload.get("unit_cost", 0)),
        "unit_price": float(payload.get("unit_price", 0)),
        "supplier": payload.get("supplier", ""),
        "lead_time_days": int(payload.get("lead_time_days", 5)),
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    items.append(item)
    write_json(INVENTORY_FILE, items)
    _log_transaction(item["id"], item["sku"], "create", item["current_stock"])
    return item


def update_item(item_id, payload):
    items = get_all_items()
    item = next((i for i in items if i["id"] == item_id), None)
    if not item:
        return None

    old_stock = item["current_stock"]
    editable_fields = [
        "sku", "name", "category", "current_stock", "reorder_point",
        "reorder_quantity", "unit_cost", "unit_price", "supplier", "lead_time_days",
    ]
    for field in editable_fields:
        if field in payload:
            item[field] = payload[field]
    item["updated_at"] = now_iso()

    write_json(INVENTORY_FILE, items)

    new_stock = item["current_stock"]
    if new_stock != old_stock:
        delta = new_stock - old_stock
        _log_transaction(item["id"], item["sku"], "adjust", delta)

    return item


def delete_item(item_id):
    items = get_all_items()
    remaining = [i for i in items if i["id"] != item_id]
    if len(remaining) == len(items):
        return False
    write_json(INVENTORY_FILE, remaining)
    return True


def record_sale(item_id, quantity):
    """Reduce stock after a sale and log the transaction."""
    item = get_item(item_id)
    if not item:
        return None
    item["current_stock"] = max(0, item["current_stock"] - quantity)
    item["updated_at"] = now_iso()
    items = get_all_items()
    items = [item if i["id"] == item_id else i for i in items]
    write_json(INVENTORY_FILE, items)
    _log_transaction(item_id, item["sku"], "sale", -quantity)
    return item


def restock_item(item_id, quantity):
    """Increase stock after a delivery/restock and log the transaction."""
    item = get_item(item_id)
    if not item:
        return None
    item["current_stock"] += quantity
    item["updated_at"] = now_iso()
    items = get_all_items()
    items = [item if i["id"] == item_id else i for i in items]
    write_json(INVENTORY_FILE, items)
    _log_transaction(item_id, item["sku"], "restock", quantity)
    return item


def low_stock_items():
    return [i for i in get_all_items() if i["current_stock"] <= i["reorder_point"]]


def _log_transaction(item_id, sku, tx_type, quantity_delta):
    append_record(TRANSACTIONS_FILE, {
        "product_id": item_id,
        "sku": sku,
        "type": tx_type,
        "quantity_delta": quantity_delta,
        "timestamp": now_iso(),
    })
