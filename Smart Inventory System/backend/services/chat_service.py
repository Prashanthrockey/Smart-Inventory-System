"""
chat_service.py
Talks to a locally running Ollama server (e.g. `ollama run llama3` or
`ollama run qwen2.5`) to answer natural-language questions about the
inventory. The service builds a compact, up-to-date context block from
the JSON data store -- current stock, low-stock items, reorder
recommendations, and any detected anomalies -- and injects it into the
prompt so the model answers with real numbers instead of guessing.
"""

import json
import os
import requests

from services.inventory_service import get_all_items, low_stock_items
from models.reorder import recommend_for_all
from models.anomaly_detection import anomaly_summary_for_all_products

OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3")

SYSTEM_PROMPT = (
    "You are the AI assistant embedded in a Smart Inventory Management System. "
    "You answer questions about stock levels, sales trends, reorder needs, and "
    "unusual inventory activity. Always base your answer on the CONTEXT data "
    "provided -- never invent SKUs, quantities, or numbers that aren't in it. "
    "If the context doesn't contain enough information to answer, say so plainly. "
    "Keep answers concise and business-focused."
)


def _build_context():
    items = get_all_items()
    low_stock = low_stock_items()
    recs = recommend_for_all(items)
    anomalies = anomaly_summary_for_all_products(items)

    context = {
        "inventory_summary": [
            {
                "sku": i["sku"],
                "name": i["name"],
                "category": i["category"],
                "current_stock": i["current_stock"],
                "reorder_point": i["reorder_point"],
            }
            for i in items
        ],
        "low_stock_items": [
            {"sku": i["sku"], "name": i["name"], "current_stock": i["current_stock"]}
            for i in low_stock
        ],
        "reorder_recommendations": [
            {
                "sku": r["sku"],
                "name": r["name"],
                "urgency": r["urgency"],
                "recommended_quantity": r["recommended_quantity"],
                "days_of_stock_left": r["days_of_stock_left"],
                "reasoning": r["reasoning"],
            }
            for r in recs if r["should_reorder"]
        ],
        "detected_anomalies": [
            {
                "sku": a["sku"],
                "name": a["name"],
                "flagged_days": [
                    {"date": d["date"], "units_sold": d["units_sold"], "reason": d["reason"]}
                    for d in a["anomalies"]
                ],
            }
            for a in anomalies
        ],
    }
    return context


def ask_assistant(user_message, conversation_history=None):
    """
    Sends the user's question to Ollama along with fresh inventory context.
    `conversation_history` is an optional list of {role, content} dicts for
    multi-turn chat continuity.
    """
    context = _build_context()
    context_block = json.dumps(context, indent=2)

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    if conversation_history:
        messages.extend(conversation_history)
    messages.append({
        "role": "user",
        "content": f"CONTEXT (live inventory data):\n{context_block}\n\nQUESTION:\n{user_message}",
    })

    try:
        response = requests.post(
            f"{OLLAMA_HOST}/api/chat",
            json={"model": OLLAMA_MODEL, "messages": messages, "stream": False},
            timeout=180,
        )
        response.raise_for_status()
        data = response.json()
        return {
            "reply": data.get("message", {}).get("content", "").strip(),
            "model": OLLAMA_MODEL,
            "ok": True,
        }
    except requests.exceptions.ConnectionError:
        return {
            "reply": (
                "I can't reach the local Ollama server. Make sure it's running "
                f"(`ollama serve`) and that the '{OLLAMA_MODEL}' model is pulled "
                f"(`ollama pull {OLLAMA_MODEL}`)."
            ),
            "model": OLLAMA_MODEL,
            "ok": False,
        }
    except requests.exceptions.RequestException as e:
        return {"reply": f"Chat assistant error: {e}", "model": OLLAMA_MODEL, "ok": False}
