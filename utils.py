from sqlalchemy.orm import Session
from sqlalchemy import func
from datetime import date
from datetime import datetime, timedelta
from pulp import LpProblem, LpVariable, lpSum, LpMinimize, value
import pandas as pd

def get_next_code(db: Session, model, filter_column=None, filter_value=None):
    """
    Finds the next available code for a given model (State, District, Facility, Department).
    If filter_column is provided (e.g. district_id), only looks at codes within that scope
    — so codes restart per parent (e.g. department codes restart per facility).
    """
    query = db.query(func.max(model.code))
    
    if filter_column is not None and filter_value is not None:
        query = query.filter(filter_column == filter_value)
    
    max_code = query.scalar()
    
    if max_code is None:
        return 1
    return max_code + 1

def get_next_turn_no(db: Session, models, facility_id: int, department_id: int):
    today = date.today()
    max_turn = db.query(func.max(models.Visit.turn_no)).filter(
        models.Visit.facility_id == facility_id,
        models.Visit.department_id == department_id,
        models.Visit.visit_date == today
    ).scalar()

    if max_turn is None:
        return 1
    return max_turn + 1

def hold_stock(db: Session, models, facility_id: int, medicine_id: int, quantity: int):
    inv = db.query(models.Inventory).filter(
        models.Inventory.facility_id == facility_id,
        models.Inventory.medicine_id == medicine_id
    ).first()

    if not inv:
        raise ValueError("Inventory record not found")
    if inv.available_stock < quantity:
        raise ValueError("Not enough stock available")

    inv.available_stock -= quantity
    inv.held_stock += quantity
    db.commit()
    db.refresh(inv)
    return inv


def release_stock(db: Session, models, facility_id: int, medicine_id: int, quantity: int):
    inv = db.query(models.Inventory).filter(
        models.Inventory.facility_id == facility_id,
        models.Inventory.medicine_id == medicine_id
    ).first()

    if inv:
        inv.held_stock = max(0, inv.held_stock - quantity)
        inv.available_stock += quantity
        db.commit()
        db.refresh(inv)
    return inv


def finalize_stock_issue(db: Session, models, facility_id: int, medicine_id: int, quantity: int):
    inv = db.query(models.Inventory).filter(
        models.Inventory.facility_id == facility_id,
        models.Inventory.medicine_id == medicine_id
    ).first()

    if inv:
        inv.held_stock = max(0, inv.held_stock - quantity)
        db.commit()
        db.refresh(inv)
    return inv

def recommend_redistribution(inventory_records):
    """
    inventory_records: list of dicts with facility_id, medicine_id, available_stock, minimum_stock
    Returns list of recommended transfers: from_facility, to_facility, medicine_id, quantity
    """
    by_medicine = {}
    for r in inventory_records:
        by_medicine.setdefault(r["medicine_id"], []).append(r)

    recommendations = []

    for medicine_id, records in by_medicine.items():
        surplus = [r for r in records if r["available_stock"] > r["minimum_stock"]]
        deficit = [r for r in records if r["available_stock"] < r["minimum_stock"]]

        if not surplus or not deficit:
            continue

        prob = LpProblem(f"Redistribution_{medicine_id}", LpMinimize)
        transfer_vars = {}
        for s in surplus:
            for d in deficit:
                var = LpVariable(f"t_{s['facility_id']}_{d['facility_id']}_{medicine_id}", lowBound=0)
                transfer_vars[(s["facility_id"], d["facility_id"])] = var

        shortage_terms = []
        shortage_terms = []
        for d in deficit:
            needed = d["minimum_stock"] - d["available_stock"]
            covered = lpSum(transfer_vars[(s["facility_id"], d["facility_id"])] for s in surplus)
            shortage_terms.append(needed - covered)
            # Never recommend sending more than what's actually needed
            prob += covered <= needed

        prob += lpSum(shortage_terms)

        for s in surplus:
            spare = s["available_stock"] - s["minimum_stock"]
            prob += lpSum(transfer_vars[(s["facility_id"], d["facility_id"])] for d in deficit) <= spare
        prob.solve()

        for (from_id, to_id), var in transfer_vars.items():
            qty = value(var)
            if qty and qty > 0.5:
                recommendations.append({
                    "medicine_id": medicine_id,
                    "from_facility_id": from_id,
                    "to_facility_id": to_id,
                    "quantity": round(qty)
                })

    return recommendations

def forecast_footfall(db: Session, models, facility_id: int):
    query = """
        SELECT visit_date as ds, count(*) as y
        FROM visits
        WHERE facility_id = :facility_id
        GROUP BY visit_date
        ORDER BY visit_date
    """
    from sqlalchemy import text
    rows = db.execute(text(query), {"facility_id": facility_id}).fetchall()

    df = pd.DataFrame(rows, columns=["ds", "y"])

    if len(df) < 14:
        avg = df["y"].mean() if len(df) > 0 else 0
        return {
            "forecast_available": False,
            "reason": f"Not enough historical data yet ({len(df)} days recorded, need at least 14)",
            "simple_average": round(avg, 1) if avg else 0
        }

    from prophet import Prophet
    df["ds"] = pd.to_datetime(df["ds"])
    model = Prophet(weekly_seasonality=True, daily_seasonality=False, yearly_seasonality=False)
    model.fit(df)

    future = model.make_future_dataframe(periods=7)
    forecast = model.predict(future)

    next_7_days = forecast[["ds", "yhat", "yhat_lower", "yhat_upper"]].tail(7)
    return {
        "forecast_available": True,
        "next_7_days": [
            {
                "date": str(row["ds"].date()),
                "predicted_visits": max(0, round(row["yhat"])),
                "range_low": max(0, round(row["yhat_lower"])),
                "range_high": max(0, round(row["yhat_high"] if "yhat_high" in row else row["yhat_upper"]))
            }
            for _, row in next_7_days.iterrows()
        ]
    }