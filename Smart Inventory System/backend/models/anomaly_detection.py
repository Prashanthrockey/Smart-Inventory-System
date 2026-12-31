"""
anomaly_detection.py
Detects unusual inventory movements (suspicious transactions, sudden spikes
or drops in sales, stock adjustments that don't fit a product's normal
pattern) using scikit-learn's IsolationForest.

IsolationForest is used here rather than a TensorFlow autoencoder because
transaction volume in a small/medium business is tabular and low-dimensional
-- exactly the regime where tree-based isolation methods are fast, need no
GPU, and work well with limited training data. TensorFlow is reserved for
the sequential demand-forecasting model in forecasting.py.
"""

import numpy as np

try:
    from sklearn.ensemble import IsolationForest
    SKLEARN_AVAILABLE = True
except ImportError:  # pragma: no cover
    SKLEARN_AVAILABLE = False

from utils.json_store import read_json

TRANSACTIONS_FILE = "transactions.json"
SALES_FILE = "sales_history.json"


def _sales_features_for_product(product_id):
    """Build a simple feature matrix from a product's daily sales:
    [units_sold, day_over_day_change]."""
    records = [r for r in read_json(SALES_FILE, default=[]) if r["product_id"] == product_id]
    records.sort(key=lambda r: r["date"])
    values = [r["units_sold"] for r in records]
    dates = [r["date"] for r in records]

    features, meta = [], []
    for i, v in enumerate(values):
        prev = values[i - 1] if i > 0 else v
        features.append([v, v - prev])
        meta.append({"date": dates[i], "units_sold": v})
    return np.array(features, dtype="float32"), meta


def _zscore_fallback(features, meta, threshold=2.5):
    """Statistical fallback used if scikit-learn isn't installed."""
    if len(features) < 3:
        return []
    values = features[:, 0]
    mean, std = values.mean(), values.std() or 1.0
    results = []
    for i, m in enumerate(meta):
        z = abs((values[i] - mean) / std)
        if z >= threshold:
            results.append({**m, "anomaly_score": round(float(z), 2), "reason": "statistical outlier (z-score)"})
    return results


def detect_sales_anomalies(product_id, contamination=0.08):
    """
    Flags days where a product's sales pattern looks unusual
    (sudden spikes, drops, or erratic swings).
    Returns a list of {date, units_sold, anomaly_score, reason}.
    """
    features, meta = _sales_features_for_product(product_id)
    if len(features) < 10:
        return []

    if not SKLEARN_AVAILABLE:
        return _zscore_fallback(features, meta)

    model = IsolationForest(contamination=contamination, random_state=42)
    labels = model.fit_predict(features)          # -1 = anomaly, 1 = normal
    scores = model.decision_function(features)     # lower = more anomalous

    results = []
    for i, label in enumerate(labels):
        if label == -1:
            delta = features[i][1]
            reason = "unusual spike in sales" if delta > 0 else "unusual drop in sales"
            results.append({
                **meta[i],
                "anomaly_score": round(float(-scores[i]), 3),
                "reason": reason,
            })
    return results


def detect_transaction_anomalies(product_id=None, contamination=0.1):
    """
    Flags suspicious stock transactions (e.g. large manual adjustments)
    across the transaction log, optionally scoped to one product.
    """
    tx = read_json(TRANSACTIONS_FILE, default=[])
    if product_id is not None:
        tx = [t for t in tx if t["product_id"] == product_id]
    if len(tx) < 10:
        return []

    features = np.array([[abs(t["quantity_delta"])] for t in tx], dtype="float32")

    if not SKLEARN_AVAILABLE:
        return _zscore_fallback(
            np.hstack([features, np.zeros_like(features)]),
            [{"date": t["timestamp"], "units_sold": t["quantity_delta"]} for t in tx],
        )

    model = IsolationForest(contamination=contamination, random_state=42)
    labels = model.fit_predict(features)
    scores = model.decision_function(features)

    results = []
    for i, label in enumerate(labels):
        if label == -1:
            results.append({
                "sku": tx[i]["sku"],
                "type": tx[i]["type"],
                "quantity_delta": tx[i]["quantity_delta"],
                "timestamp": tx[i]["timestamp"],
                "anomaly_score": round(float(-scores[i]), 3),
                "reason": "unusually large stock movement",
            })
    return results


def anomaly_summary_for_all_products(inventory_items):
    """Convenience helper: run sales-anomaly detection across the whole catalog."""
    summary = []
    for item in inventory_items:
        anomalies = detect_sales_anomalies(item["id"])
        if anomalies:
            summary.append({
                "product_id": item["id"],
                "sku": item["sku"],
                "name": item["name"],
                "anomalies": anomalies,
            })
    return summary
