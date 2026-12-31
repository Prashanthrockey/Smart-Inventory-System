"""
app.py
Flask backend for the AI-Powered Smart Inventory Management System.

Run with:
    cd backend
    pip install -r requirements.txt
    python app.py

Serves a JSON API on http://localhost:5000 and the static frontend at
http://localhost:5000/
"""

import os
from flask import Flask, jsonify, request, send_from_directory

from services import inventory_service, chat_service
from models import forecasting, anomaly_detection, reorder

FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend")

app = Flask(__name__, static_folder=FRONTEND_DIR, static_url_path="")


# ---------------------------------------------------------------------------
# Static frontend
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return send_from_directory(FRONTEND_DIR, "index.html")


# ---------------------------------------------------------------------------
# Inventory CRUD
# ---------------------------------------------------------------------------

@app.route("/api/inventory", methods=["GET"])
def api_get_inventory():
    return jsonify(inventory_service.get_all_items())


@app.route("/api/inventory/<int:item_id>", methods=["GET"])
def api_get_item(item_id):
    item = inventory_service.get_item(item_id)
    if not item:
        return jsonify({"error": "Item not found"}), 404
    return jsonify(item)


@app.route("/api/inventory", methods=["POST"])
def api_create_item():
    payload = request.get_json(force=True)
    if not payload.get("sku") or not payload.get("name"):
        return jsonify({"error": "sku and name are required"}), 400
    if inventory_service.get_item_by_sku(payload["sku"]):
        return jsonify({"error": f"SKU {payload['sku']} already exists"}), 409
    item = inventory_service.create_item(payload)
    return jsonify(item), 201


@app.route("/api/inventory/<int:item_id>", methods=["PUT", "PATCH"])
def api_update_item(item_id):
    payload = request.get_json(force=True)
    item = inventory_service.update_item(item_id, payload)
    if not item:
        return jsonify({"error": "Item not found"}), 404
    return jsonify(item)


@app.route("/api/inventory/<int:item_id>", methods=["DELETE"])
def api_delete_item(item_id):
    ok = inventory_service.delete_item(item_id)
    if not ok:
        return jsonify({"error": "Item not found"}), 404
    return jsonify({"deleted": item_id})


@app.route("/api/inventory/<int:item_id>/sale", methods=["POST"])
def api_record_sale(item_id):
    payload = request.get_json(force=True)
    quantity = int(payload.get("quantity", 1))
    item = inventory_service.record_sale(item_id, quantity)
    if not item:
        return jsonify({"error": "Item not found"}), 404
    return jsonify(item)


@app.route("/api/inventory/<int:item_id>/restock", methods=["POST"])
def api_restock(item_id):
    payload = request.get_json(force=True)
    quantity = int(payload.get("quantity", 1))
    item = inventory_service.restock_item(item_id, quantity)
    if not item:
        return jsonify({"error": "Item not found"}), 404
    return jsonify(item)


@app.route("/api/inventory/low-stock", methods=["GET"])
def api_low_stock():
    return jsonify(inventory_service.low_stock_items())


# ---------------------------------------------------------------------------
# AI: forecasting, anomaly detection, reorder recommendations
# ---------------------------------------------------------------------------

@app.route("/api/forecast/<int:item_id>", methods=["GET"])
def api_forecast(item_id):
    item = inventory_service.get_item(item_id)
    if not item:
        return jsonify({"error": "Item not found"}), 404
    horizon = int(request.args.get("days", 7))
    result = forecasting.forecast_demand(item_id, horizon_days=horizon)
    result["stockout_in_days"] = forecasting.days_until_stockout(item_id, item["current_stock"])
    return jsonify(result)


@app.route("/api/anomalies", methods=["GET"])
def api_anomalies():
    items = inventory_service.get_all_items()
    return jsonify(anomaly_detection.anomaly_summary_for_all_products(items))


@app.route("/api/anomalies/<int:item_id>", methods=["GET"])
def api_anomalies_for_item(item_id):
    sales_anomalies = anomaly_detection.detect_sales_anomalies(item_id)
    tx_anomalies = anomaly_detection.detect_transaction_anomalies(item_id)
    return jsonify({"sales_anomalies": sales_anomalies, "transaction_anomalies": tx_anomalies})


@app.route("/api/reorder-recommendations", methods=["GET"])
def api_reorder_recommendations():
    items = inventory_service.get_all_items()
    return jsonify(reorder.recommend_for_all(items))


# ---------------------------------------------------------------------------
# AI chat assistant (Ollama)
# ---------------------------------------------------------------------------

@app.route("/api/chat", methods=["POST"])
def api_chat():
    payload = request.get_json(force=True)
    message = payload.get("message", "").strip()
    history = payload.get("history", [])
    if not message:
        return jsonify({"error": "message is required"}), 400
    result = chat_service.ask_assistant(message, conversation_history=history)
    return jsonify(result)


# ---------------------------------------------------------------------------
# Dashboard summary (single call for the frontend to render everything)
# ---------------------------------------------------------------------------

@app.route("/api/dashboard-summary", methods=["GET"])
def api_dashboard_summary():
    items = inventory_service.get_all_items()
    low_stock = inventory_service.low_stock_items()
    recs = reorder.recommend_for_all(items)
    anomalies = anomaly_detection.anomaly_summary_for_all_products(items)

    total_value = sum(i["current_stock"] * i["unit_cost"] for i in items)

    return jsonify({
        "total_items": len(items),
        "total_units": sum(i["current_stock"] for i in items),
        "total_inventory_value": round(total_value, 2),
        "low_stock_count": len(low_stock),
        "critical_reorders": [r for r in recs if r["urgency"] == "critical"],
        "warning_reorders": [r for r in recs if r["urgency"] == "warning"],
        "anomaly_count": sum(len(a["anomalies"]) for a in anomalies),
        "anomalies": anomalies,
    })


if __name__ == "__main__":
    app.run(debug=True, port=5000)
