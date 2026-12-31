"""
forecasting.py
Demand forecasting using a small TensorFlow/Keras LSTM trained per-product
on its recent sales history. Falls back to a moving-average heuristic if
TensorFlow isn't installed or there isn't enough history yet -- this keeps
the rest of the app usable while the ML dependency is being set up.

The model is intentionally small: this is a prototype forecasting a few
units of daily demand, not a production time-series pipeline.
"""

import numpy as np

try:
    import tensorflow as tf
    from tensorflow.keras import layers, models
    TF_AVAILABLE = True
except ImportError:  # pragma: no cover - allows the app to run without TF installed
    TF_AVAILABLE = False

from utils.json_store import read_json

SALES_FILE = "sales_history.json"
WINDOW_SIZE = 7          # days of history used to predict the next day
MIN_HISTORY_FOR_MODEL = 21  # below this, use the moving-average fallback

_model_cache = {}  # product_id -> trained keras model (in-memory, per process)


def _sales_series_for_product(product_id):
    records = read_json(SALES_FILE, default=[])
    series = [r for r in records if r["product_id"] == product_id]
    series.sort(key=lambda r: r["date"])
    return [r["units_sold"] for r in series], [r["date"] for r in series]


def _make_windows(values, window=WINDOW_SIZE):
    X, y = [], []
    for i in range(len(values) - window):
        X.append(values[i:i + window])
        y.append(values[i + window])
    return np.array(X, dtype="float32"), np.array(y, dtype="float32")


def _build_model(window=WINDOW_SIZE):
    model = models.Sequential([
        layers.Input(shape=(window, 1)),
        layers.LSTM(16, activation="tanh"),
        layers.Dense(8, activation="relu"),
        layers.Dense(1),
    ])
    model.compile(optimizer="adam", loss="mse")
    return model


def _train_for_product(product_id, values):
    X, y = _make_windows(values)
    if len(X) < 5:
        return None
    X = X.reshape((X.shape[0], X.shape[1], 1))
    model = _build_model()
    model.fit(X, y, epochs=40, verbose=0)
    _model_cache[product_id] = model
    return model


def _moving_average_forecast(values, horizon):
    """Simple fallback: weighted moving average of the last 14 days,
    with mild recency weighting, repeated across the horizon."""
    window = values[-14:] if len(values) >= 14 else values
    if not window:
        return [0] * horizon
    weights = np.linspace(1, 2, num=len(window))
    avg = float(np.average(window, weights=weights))
    return [round(max(avg, 0), 1) for _ in range(horizon)]


def forecast_demand(product_id, horizon_days=7):
    """
    Returns a dict:
      {
        "method": "lstm" | "moving_average",
        "forecast": [ {"date_offset": 1, "predicted_units": 5.2}, ... ],
        "total_predicted_units": 34.7
      }
    """
    values, dates = _sales_series_for_product(product_id)

    if not values:
        return {"method": "none", "forecast": [], "total_predicted_units": 0}

    if not TF_AVAILABLE or len(values) < MIN_HISTORY_FOR_MODEL:
        preds = _moving_average_forecast(values, horizon_days)
        method = "moving_average"
    else:
        model = _model_cache.get(product_id) or _train_for_product(product_id, values)
        if model is None:
            preds = _moving_average_forecast(values, horizon_days)
            method = "moving_average"
        else:
            window = list(values[-WINDOW_SIZE:])
            preds = []
            for _ in range(horizon_days):
                x = np.array(window[-WINDOW_SIZE:], dtype="float32").reshape(1, WINDOW_SIZE, 1)
                pred = float(model.predict(x, verbose=0)[0][0])
                pred = max(pred, 0)
                preds.append(round(pred, 1))
                window.append(pred)
            method = "lstm"

    forecast = [
        {"date_offset": i + 1, "predicted_units": preds[i]}
        for i in range(horizon_days)
    ]
    return {
        "method": method,
        "forecast": forecast,
        "total_predicted_units": round(sum(preds), 1),
    }


def days_until_stockout(product_id, current_stock, horizon_days=30):
    """Estimate how many days of stock remain given the forecast curve."""
    result = forecast_demand(product_id, horizon_days=horizon_days)
    remaining = current_stock
    for point in result["forecast"]:
        remaining -= point["predicted_units"]
        if remaining <= 0:
            return point["date_offset"]
    return None  # won't stock out within the horizon
