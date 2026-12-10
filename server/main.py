import math
from datetime import UTC, datetime, timedelta
from itertools import count

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from typing import List, Optional
from pydantic import BaseModel, Field
from mock_data import inventory_items, orders, demand_forecasts, backlog_items, spending_summary, monthly_spending, category_spending, recent_transactions, purchase_orders

app = FastAPI(title="Factory Inventory Management System")

def _json_safe(value):
    """Replace NaN and infinities, which are not valid JSON, so an error body can echo them."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value

@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    """Same 422 body as FastAPI's default, except that a rejected NaN or inf is echoed as text.

    The default handler fails on those values and turns a client error into a 500.
    """
    return JSONResponse(status_code=422, content={"detail": _json_safe(jsonable_encoder(exc.errors()))})

# Quarter mapping for date filtering
QUARTER_MAP = {
    'Q1-2025': ['2025-01', '2025-02', '2025-03'],
    'Q2-2025': ['2025-04', '2025-05', '2025-06'],
    'Q3-2025': ['2025-07', '2025-08', '2025-09'],
    'Q4-2025': ['2025-10', '2025-11', '2025-12']
}

def filter_by_month(items: list, month: Optional[str]) -> list:
    """Filter items by month/quarter based on order_date field"""
    if not month or month == 'all':
        return items

    if month.startswith('Q'):
        # Handle quarters
        if month in QUARTER_MAP:
            months = QUARTER_MAP[month]
            return [item for item in items if any(m in item.get('order_date', '') for m in months)]
    else:
        # Direct month match
        return [item for item in items if month in item.get('order_date', '')]

    return items

def apply_filters(items: list, warehouse: Optional[str] = None, category: Optional[str] = None,
                 status: Optional[str] = None) -> list:
    """Apply common filters to a list of items"""
    filtered = items

    if warehouse and warehouse != 'all':
        filtered = [item for item in filtered if item.get('warehouse') == warehouse]

    if category and category != 'all':
        filtered = [item for item in filtered if item.get('category', '').lower() == category.lower()]

    if status and status != 'all':
        filtered = [item for item in filtered if item.get('status', '').lower() == status.lower()]

    return filtered

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Data models
class InventoryItem(BaseModel):
    id: str
    sku: str
    name: str
    category: str
    warehouse: str
    quantity_on_hand: int
    reorder_point: int
    unit_cost: float
    location: str
    last_updated: str

class Order(BaseModel):
    id: str
    order_number: str
    customer: str
    items: List[dict]
    status: str
    order_date: str
    expected_delivery: str
    total_value: float
    actual_delivery: Optional[str] = None
    warehouse: Optional[str] = None
    category: Optional[str] = None

class DemandForecast(BaseModel):
    id: str
    item_sku: str
    item_name: str
    current_demand: int
    forecasted_demand: int
    trend: str
    period: str
    # Added for the restocking feature: price and supplier lead time per unit of the SKU
    unit_cost: Optional[float] = None
    lead_time_days: Optional[int] = None

class BacklogItem(BaseModel):
    id: str
    order_id: str
    item_sku: str
    item_name: str
    quantity_needed: int
    quantity_available: int
    days_delayed: int
    priority: str
    has_purchase_order: Optional[bool] = False

class PurchaseOrder(BaseModel):
    id: str
    backlog_item_id: str
    supplier_name: str
    quantity: int
    unit_cost: float
    expected_delivery_date: str
    status: str
    created_date: str
    notes: Optional[str] = None

class CreatePurchaseOrderRequest(BaseModel):
    backlog_item_id: str
    supplier_name: str
    quantity: int
    unit_cost: float
    expected_delivery_date: str
    notes: Optional[str] = None

# Restocking limits. The ceiling keeps the budget finite and far from the float precision limit.
MAX_BUDGET_USD = 1_000_000_000
MAX_ORDER_LINES = 100
MAX_SKU_LENGTH = 64

# Restocking models
class RestockingLine(BaseModel):
    """One recommended line: what to buy for a SKU within the budget."""
    sku: str
    name: str
    trend: str
    current_demand: int
    forecasted_demand: int
    stock_on_hand: int
    quantity_needed: int  # units missing to cover the forecast
    quantity: int  # units the budget allows, never above quantity_needed
    unit_cost: float
    line_total: float
    lead_time_days: int

class RestockingRecommendation(BaseModel):
    budget: float
    max_budget: float  # budget that would fund every quantity_needed; the slider's upper bound
    total_cost: float
    remaining_budget: float
    items: List[RestockingLine]

class RestockingOrderItem(BaseModel):
    sku: str = Field(max_length=MAX_SKU_LENGTH)
    quantity: int = Field(gt=0)

class CreateRestockingOrderRequest(BaseModel):
    budget: float = Field(ge=0, le=MAX_BUDGET_USD)  # le also rejects inf and NaN
    items: List[RestockingOrderItem] = Field(min_length=1, max_length=MAX_ORDER_LINES)

class RestockingOrderLine(BaseModel):
    sku: str
    name: str
    quantity: int
    unit_cost: float
    line_total: float
    lead_time_days: int

class RestockingOrder(BaseModel):
    id: str
    order_number: str
    status: str
    submitted_at: str
    budget: float
    total_cost: float
    lead_time_days: int  # longest supplier lead time among the lines
    expected_delivery: str
    items: List[RestockingOrderLine]

# API endpoints
@app.get("/")
def root():
    return {"message": "Factory Inventory Management System API", "version": "1.0.0"}

@app.get("/api/inventory", response_model=List[InventoryItem])
def get_inventory(
    warehouse: Optional[str] = None,
    category: Optional[str] = None
):
    """Get all inventory items with optional filtering"""
    return apply_filters(inventory_items, warehouse, category)

@app.get("/api/inventory/{item_id}", response_model=InventoryItem)
def get_inventory_item(item_id: str):
    """Get a specific inventory item"""
    item = next((item for item in inventory_items if item["id"] == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    return item

@app.get("/api/orders", response_model=List[Order])
def get_orders(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get all orders with optional filtering"""
    filtered_orders = apply_filters(orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)
    return filtered_orders

@app.get("/api/orders/{order_id}", response_model=Order)
def get_order(order_id: str):
    """Get a specific order"""
    order = next((order for order in orders if order["id"] == order_id), None)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    return order

@app.get("/api/demand", response_model=List[DemandForecast])
def get_demand_forecasts():
    """Get demand forecasts"""
    return demand_forecasts

@app.get("/api/backlog", response_model=List[BacklogItem])
def get_backlog():
    """Get backlog items with purchase order status"""
    # Add has_purchase_order flag to each backlog item
    result = []
    for item in backlog_items:
        item_dict = dict(item)
        # Check if this backlog item has a purchase order
        has_po = any(po["backlog_item_id"] == item["id"] for po in purchase_orders)
        item_dict["has_purchase_order"] = has_po
        result.append(item_dict)
    return result

@app.get("/api/dashboard/summary")
def get_dashboard_summary(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get summary statistics for dashboard with optional filtering"""
    # Filter inventory
    filtered_inventory = apply_filters(inventory_items, warehouse, category)

    # Filter orders
    filtered_orders = apply_filters(orders, warehouse, category, status)
    filtered_orders = filter_by_month(filtered_orders, month)

    total_inventory_value = sum(item["quantity_on_hand"] * item["unit_cost"] for item in filtered_inventory)
    low_stock_items = len([item for item in filtered_inventory if item["quantity_on_hand"] <= item["reorder_point"]])
    pending_orders = len([order for order in filtered_orders if order["status"] in ["Processing", "Backordered"]])
    total_backlog_items = len(backlog_items)

    return {
        "total_inventory_value": round(total_inventory_value, 2),
        "low_stock_items": low_stock_items,
        "pending_orders": pending_orders,
        "total_backlog_items": total_backlog_items,
        "total_orders_value": sum(order["total_value"] for order in filtered_orders)
    }

@app.get("/api/spending/summary")
def get_spending_summary():
    """Get spending summary statistics"""
    return spending_summary

@app.get("/api/spending/monthly")
def get_monthly_spending():
    """Get monthly spending breakdown"""
    return monthly_spending

@app.get("/api/spending/categories")
def get_category_spending():
    """Get spending by category"""
    return category_spending

@app.get("/api/spending/transactions")
def get_recent_transactions():
    """Get recent transactions"""
    return recent_transactions

def filter_orders(warehouse: Optional[str], category: Optional[str], status: Optional[str],
                  month: Optional[str]) -> list:
    """Orders matching the global filter bar, so reports agree with the other pages"""
    return filter_by_month(apply_filters(orders, warehouse, category, status), month)

@app.get("/api/reports/quarterly")
def get_quarterly_reports(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get quarterly performance reports with optional filtering"""
    # Calculate quarterly statistics from the filtered orders
    quarters = {}

    for order in filter_orders(warehouse, category, status, month):
        order_date = order.get('order_date', '')
        # Determine quarter
        if '2025-01' in order_date or '2025-02' in order_date or '2025-03' in order_date:
            quarter = 'Q1-2025'
        elif '2025-04' in order_date or '2025-05' in order_date or '2025-06' in order_date:
            quarter = 'Q2-2025'
        elif '2025-07' in order_date or '2025-08' in order_date or '2025-09' in order_date:
            quarter = 'Q3-2025'
        elif '2025-10' in order_date or '2025-11' in order_date or '2025-12' in order_date:
            quarter = 'Q4-2025'
        else:
            continue

        if quarter not in quarters:
            quarters[quarter] = {
                'quarter': quarter,
                'total_orders': 0,
                'total_revenue': 0,
                'delivered_orders': 0,
                'avg_order_value': 0
            }

        quarters[quarter]['total_orders'] += 1
        quarters[quarter]['total_revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            quarters[quarter]['delivered_orders'] += 1

    # Calculate averages and fulfillment rate
    result = []
    for q, data in quarters.items():
        if data['total_orders'] > 0:
            data['avg_order_value'] = round(data['total_revenue'] / data['total_orders'], 2)
            data['fulfillment_rate'] = round((data['delivered_orders'] / data['total_orders']) * 100, 1)
        result.append(data)

    # Sort by quarter
    result.sort(key=lambda x: x['quarter'])
    return result

@app.get("/api/reports/monthly-trends")
def get_monthly_trends(
    warehouse: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    month: Optional[str] = None
):
    """Get month-over-month trends with optional filtering"""
    months = {}

    for order in filter_orders(warehouse, category, status, month):
        order_date = order.get('order_date', '')
        if not order_date:
            continue

        # Extract month (format: YYYY-MM-DD); not named `month`, which is the filter parameter
        order_month = order_date[:7]  # Gets YYYY-MM

        if order_month not in months:
            months[order_month] = {
                'month': order_month,
                'order_count': 0,
                'revenue': 0,
                'delivered_count': 0
            }

        months[order_month]['order_count'] += 1
        months[order_month]['revenue'] += order.get('total_value', 0)
        if order.get('status') == 'Delivered':
            months[order_month]['delivered_count'] += 1

    # Convert to list and sort
    result = list(months.values())
    result.sort(key=lambda x: x['month'])
    return result

# --- Restocking: budget-based recommendations and submitted orders ---

# Amounts are floats in USD, like the rest of this API; these absorb float error where it matters.
FLOAT_EPSILON_USD = 1e-9  # keeps 19.2 // 6.4 (2.0 in floats, three units in money) from coming out one short
BUDGET_TOLERANCE_USD = 0.005  # half a cent: an order totalling exactly the budget is accepted

# Submitted restocking orders live in process memory only, like every other dataset here.
restocking_orders: List[dict] = []
# next() on itertools.count is atomic in CPython, so two concurrent POSTs never share an id.
_restocking_sequence = count(1)

def _utc_now() -> datetime:
    """Current time in UTC, in one place so that tests can pin the clock."""
    return datetime.now(tz=UTC)

def build_restocking_candidates() -> List[dict]:
    """Forecast items worth restocking, best first.

    An item qualifies when its trend is not "decreasing", it has a unit cost and a lead
    time, and its forecasted demand exceeds the stock on hand. A SKU missing from the inventory is
    treated as having no stock on record (only one forecast SKU is in the inventory).
    Rising trends rank before stable ones, then by relative demand growth.
    """
    # A SKU kept in several warehouses has the sum of their stock: restocking is not per warehouse.
    stock_by_sku: dict = {}
    for item in inventory_items:
        stock_by_sku[item["sku"]] = stock_by_sku.get(item["sku"], 0) + item["quantity_on_hand"]
    candidates = []
    for forecast in demand_forecasts:
        # No cost or no lead time means we cannot price or date the item: it is not offered.
        if forecast["trend"] == "decreasing" or not forecast.get("unit_cost") or not forecast.get("lead_time_days"):
            continue
        stock = stock_by_sku.get(forecast["item_sku"], 0)
        needed = forecast["forecasted_demand"] - stock
        if needed <= 0:
            continue
        current = forecast["current_demand"]
        growth = (forecast["forecasted_demand"] - current) / current if current else 0.0
        candidates.append({
            "sku": forecast["item_sku"],
            "name": forecast["item_name"],
            "trend": forecast["trend"],
            "current_demand": current,
            "forecasted_demand": forecast["forecasted_demand"],
            "stock_on_hand": stock,
            "quantity_needed": needed,
            "unit_cost": forecast["unit_cost"],
            "lead_time_days": forecast["lead_time_days"],
            "growth": growth,
        })
    candidates.sort(key=lambda candidate: (candidate["trend"] != "increasing", -candidate["growth"]))
    return candidates

@app.get("/api/restocking/recommendations", response_model=RestockingRecommendation)
def get_restocking_recommendations(budget: float = Query(0, ge=0, le=MAX_BUDGET_USD)):
    """Recommend what to restock for a budget, highest priority first.

    The budget defaults to 0, which recommends nothing but still reports `max_budget`.
    It is taken to the cent, so an order may exceed a sub-cent budget by under half a cent.
    A budget that is negative, not a number or above the ceiling is a 422.
    """
    candidates = build_restocking_candidates()
    max_budget = round(sum(candidate["quantity_needed"] * candidate["unit_cost"] for candidate in candidates), 2)

    remaining = round(budget, 2)
    lines = []
    for candidate in candidates:
        # Greedy fill in priority order: buy as much of an item as the remaining budget
        # allows, then move on, so cheaper lower-priority items can still use leftover money.
        affordable = int((remaining + FLOAT_EPSILON_USD) // candidate["unit_cost"])
        quantity = min(candidate["quantity_needed"], affordable)
        if quantity <= 0:
            continue
        line_total = round(quantity * candidate["unit_cost"], 2)
        remaining = round(remaining - line_total, 2)
        lines.append(RestockingLine(
            sku=candidate["sku"], name=candidate["name"], trend=candidate["trend"],
            current_demand=candidate["current_demand"], forecasted_demand=candidate["forecasted_demand"],
            stock_on_hand=candidate["stock_on_hand"], quantity_needed=candidate["quantity_needed"],
            quantity=quantity, unit_cost=candidate["unit_cost"], line_total=line_total,
            lead_time_days=candidate["lead_time_days"],
        ))

    return RestockingRecommendation(
        budget=budget,
        max_budget=max_budget,
        total_cost=round(budget - remaining, 2),
        remaining_budget=remaining,
        items=lines,
    )

@app.post("/api/restocking/orders", response_model=RestockingOrder, status_code=201)
def create_restocking_order(request: CreateRestockingOrderRequest):
    """Submit a restocking order. Prices and lead times come from the server data, never the client.

    Returns 201 with the stored order. 400: a SKU that is repeated or not eligible, a quantity
    above the units needed, or a total above the budget. 422: a malformed request.
    """
    eligible = {candidate["sku"]: candidate for candidate in build_restocking_candidates()}

    lines = []
    seen = set()
    for item in request.items:
        if item.sku in seen:
            raise HTTPException(status_code=400, detail=f"SKU {item.sku} appears more than once")
        seen.add(item.sku)
        candidate = eligible.get(item.sku)
        if candidate is None:
            raise HTTPException(status_code=400, detail=f"SKU {item.sku} is not eligible for restocking")
        if item.quantity > candidate["quantity_needed"]:
            raise HTTPException(
                status_code=400,
                detail=f"Quantity {item.quantity} for {item.sku} exceeds the {candidate['quantity_needed']} units needed",
            )
        lines.append(RestockingOrderLine(
            sku=item.sku, name=candidate["name"], quantity=item.quantity,
            unit_cost=candidate["unit_cost"],
            line_total=round(item.quantity * candidate["unit_cost"], 2),
            lead_time_days=candidate["lead_time_days"],
        ))

    total_cost = round(sum(line.line_total for line in lines), 2)
    if total_cost > request.budget + BUDGET_TOLERANCE_USD:
        raise HTTPException(status_code=400, detail=f"Order total {total_cost} exceeds the budget {request.budget}")

    sequence = next(_restocking_sequence)
    now = _utc_now()
    lead_time_days = max(line.lead_time_days for line in lines)
    order = RestockingOrder(
        id=str(sequence),
        order_number=f"RST-{sequence:04d}",
        status="Submitted",
        submitted_at=now.isoformat(timespec="seconds"),
        budget=request.budget,
        total_cost=total_cost,
        lead_time_days=lead_time_days,
        expected_delivery=(now + timedelta(days=lead_time_days)).date().isoformat(),
        items=lines,
    )
    restocking_orders.append(order.model_dump())
    return order

@app.get("/api/restocking/orders", response_model=List[RestockingOrder])
def get_restocking_orders():
    """Submitted restocking orders, newest first (by order number, not by storage order)."""
    return sorted(restocking_orders, key=lambda order: int(order["id"]), reverse=True)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
