"""
reorder.py
Combines the demand forecast with current stock, reorder point, and
supplier lead time to produce a concrete reorder recommendation per item.
"""

from models.forecasting import forecast_demand, days_until_stockout


def recommend_for_item(item, safety_stock_days=3):
    """
    Returns a recommendation dict:
      {
        product_id, sku, name, current_stock, reorder_point,
        predicted_daily_demand, days_of_stock_left, should_reorder,
        urgency: "critical" | "warning" | "ok",
        recommended_quantity, reasoning
      }
    """
    horizon = max(item["lead_time_days"] + safety_stock_days, 14)
    forecast = forecast_demand(item["id"], horizon_days=horizon)
    daily_rates = [p["predicted_units"] for p in forecast["forecast"]] or [0]
    avg_daily_demand = sum(daily_rates) / len(daily_rates)

    stockout_day = days_until_stockout(item["id"], item["current_stock"], horizon_days=horizon)

    lead_time = item["lead_time_days"]
    demand_during_lead_time = avg_daily_demand * lead_time
    safety_stock = avg_daily_demand * safety_stock_days
    reorder_threshold = demand_during_lead_time + safety_stock

    should_reorder = (
        item["current_stock"] <= item["reorder_point"]
        or item["current_stock"] <= reorder_threshold
        or (stockout_day is not None and stockout_day <= lead_time)
    )

    if stockout_day is not None and stockout_day <= max(lead_time - 1, 1):
        urgency = "critical"
    elif should_reorder:
        urgency = "warning"
    else:
        urgency = "ok"

    recommended_quantity = 0
    reasoning_parts = []
    if should_reorder:
        target_cover_days = lead_time + safety_stock_days + 14  # cover lead time + 2 weeks
        target_stock = round(avg_daily_demand * target_cover_days)
        recommended_quantity = max(target_stock - item["current_stock"], item["reorder_quantity"])
        reasoning_parts.append(
            f"Forecasted demand is ~{avg_daily_demand:.1f} units/day; "
            f"supplier lead time is {lead_time} days."
        )
        if stockout_day is not None:
            reasoning_parts.append(f"Projected to run out in ~{stockout_day} day(s).")
        else:
            reasoning_parts.append("Current stock is below the configured reorder point or safety threshold.")
    else:
        reasoning_parts.append(
            f"Stock ({item['current_stock']}) comfortably covers forecasted demand "
            f"through the {lead_time}-day lead time."
        )

    return {
        "product_id": item["id"],
        "sku": item["sku"],
        "name": item["name"],
        "current_stock": item["current_stock"],
        "reorder_point": item["reorder_point"],
        "predicted_daily_demand": round(avg_daily_demand, 2),
        "days_of_stock_left": stockout_day,
        "should_reorder": should_reorder,
        "urgency": urgency,
        "recommended_quantity": int(recommended_quantity),
        "forecast_method": forecast["method"],
        "reasoning": " ".join(reasoning_parts),
    }


def recommend_for_all(items, safety_stock_days=3):
    recs = [recommend_for_item(item, safety_stock_days) for item in items]
    order = {"critical": 0, "warning": 1, "ok": 2}
    recs.sort(key=lambda r: order[r["urgency"]])
    return recs
