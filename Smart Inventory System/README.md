# Stockroom — AI-Powered Smart Inventory Management System

A prototype inventory system that pairs everyday CRUD operations with three
AI components: demand forecasting, anomaly detection, and a local LLM chat
assistant. All data lives in JSON files — no database or cloud services
required.

## Tech stack

| Layer            | Choice                                    |
|-------------------|--------------------------------------------|
| Frontend          | HTML, CSS, vanilla JavaScript, Chart.js    |
| Backend           | Flask (Python)                             |
| Storage           | JSON files (`backend/data/*.json`)         |
| Forecasting       | TensorFlow/Keras (LSTM), with a moving-average fallback |
| Anomaly detection | scikit-learn `IsolationForest`, with a z-score fallback |
| Chat assistant    | Ollama (Llama 3 or Qwen), called over HTTP |
| Data processing   | Pandas / NumPy                             |

**Why two ML libraries?** Forecasting is a sequential problem (predicting
tomorrow's demand from a run of days), which is what TensorFlow's LSTM is
for. Anomaly detection over the transaction log is a tabular, low-dimensional
problem, where a tree-based isolation method (scikit-learn) is faster,
needs far less data, and needs no GPU. Both models fall back to a simple
statistical method automatically if the ML library or enough history isn't
available yet, so the app is always usable, even on a fresh install with
little sales data.

## Project structure

```
smart-inventory/
├── backend/
│   ├── app.py                  # Flask app + all API routes
│   ├── requirements.txt
│   ├── models/
│   │   ├── forecasting.py      # TensorFlow LSTM demand forecasting
│   │   ├── anomaly_detection.py# scikit-learn IsolationForest
│   │   └── reorder.py          # Reorder recommendation logic
│   ├── services/
│   │   ├── inventory_service.py# CRUD + stock movement logging
│   │   └── chat_service.py     # Ollama integration
│   ├── utils/
│   │   └── json_store.py       # Generic JSON read/write helpers
│   └── data/
│       ├── inventory.json      # Seed catalog (5 sample products)
│       ├── sales_history.json  # 90 days of synthetic sales per product
│       └── transactions.json   # Stock movement log (starts empty)
└── frontend/
    ├── index.html
    ├── css/style.css
    └── js/app.js
```

## Setup

### 1. Backend

```bash
cd backend
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

> TensorFlow is a large dependency. If you just want to try the app without
> it, skip installing `tensorflow` — forecasting will automatically use the
> moving-average fallback instead of the LSTM model.

### 2. Ollama (for the chat assistant)

```bash
# Install from https://ollama.com, then:
ollama pull llama3        # or: ollama pull qwen2.5
ollama serve               # starts the local API on http://localhost:11434
```

The chat feature works without Ollama running — the assistant will just
reply that it can't reach the server. Everything else (dashboard, CRUD,
forecasting, anomaly detection) works independently of Ollama.

### 3. Run

```bash
cd backend
python app.py
```

Open **http://localhost:5000** — Flask serves both the API and the static
frontend.

### Configuration

Set these environment variables to point at a different Ollama host/model:

```bash
export OLLAMA_HOST=http://localhost:11434
export OLLAMA_MODEL=llama3
```

## How the AI pieces work

**Forecasting (`models/forecasting.py`)** — trains a small per-product LSTM
on that product's daily sales history (7-day sliding window → next-day
prediction) and rolls it forward to build a multi-day forecast. Falls back
to a recency-weighted moving average if TensorFlow isn't installed or a
product has under 21 days of history.

**Anomaly detection (`models/anomaly_detection.py`)** — runs
`IsolationForest` over each product's daily sales (and separately over the
stock-transaction log) to flag days or movements that don't fit the normal
pattern — sudden spikes, drops, or unusually large manual adjustments. The
`contamination` parameter controls sensitivity (default ~8% of points
flagged); tune it down for a quieter feed.

**Reorder recommendations (`models/reorder.py`)** — combines the forecast,
current stock, the product's reorder point, and supplier lead time into an
urgency rating (`critical` / `warning` / `ok`) and a suggested order
quantity that covers the lead time plus a safety-stock buffer.

**Chat assistant (`services/chat_service.py`)** — on every question, builds
a fresh JSON context block (inventory summary, low-stock items, active
reorder recommendations, detected anomalies) and sends it to Ollama
alongside the question, so answers are grounded in the current data instead
of the model guessing.

## API reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET    | `/api/inventory` | List all items |
| GET    | `/api/inventory/<id>` | Get one item |
| POST   | `/api/inventory` | Create an item |
| PUT/PATCH | `/api/inventory/<id>` | Update an item |
| DELETE | `/api/inventory/<id>` | Delete an item |
| POST   | `/api/inventory/<id>/sale` | Record a sale (`{"quantity": n}`) |
| POST   | `/api/inventory/<id>/restock` | Record a restock (`{"quantity": n}`) |
| GET    | `/api/inventory/low-stock` | Items at or below reorder point |
| GET    | `/api/forecast/<id>?days=7` | Demand forecast for a product |
| GET    | `/api/anomalies` | Anomaly summary across the catalog |
| GET    | `/api/anomalies/<id>` | Anomalies for one product |
| GET    | `/api/reorder-recommendations` | Ranked reorder recommendations |
| POST   | `/api/chat` | Ask the AI assistant (`{"message": "...", "history": [...]}`) |
| GET    | `/api/dashboard-summary` | Aggregated stats for the dashboard |

## Notes on the sample data

`sales_history.json` is synthetic — 90 days per product with weekly
seasonality, a mild trend, and noise — with two intentional anomalies
seeded near the end of the series (a sales spike on `SKU-1002` and a
sales stall on `SKU-2002`) so the anomaly detector and the "critical"
reorder recommendations have something real to catch out of the box.
Replace it with real sales exports to use this on an actual catalog.

## Known limitations (it's a prototype)

- JSON-file storage has no transactional guarantees beyond the basic
  file-lock in `json_store.py` — fine for a single-user prototype, not for
  concurrent production traffic.
- The LSTM models train in-memory per process and aren't persisted to disk;
  they retrain on first forecast request after a restart.
- `IsolationForest`'s `contamination` parameter always flags roughly that
  fraction of points, even if nothing is truly anomalous — treat the
  anomaly feed as a triage list, not a certainty.
