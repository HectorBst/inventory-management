"""Budget-based restocking: rank demand forecasts, fill a budget, price an order.

Pure functions with no FastAPI dependency, so the allocation rule can be tested on
its own. Money is handled in whole cents: with floats, floor(0.3 / 0.1) == 2.
"""
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Iterable, List, Tuple

CENTS_PER_DOLLAR = 100
# Slider granularity in dollars; max_budget is rounded up to a multiple of it so a
# slider stepping by this amount can always reach the full plan.
BUDGET_STEP = 500
# Restock items whose demand is rising first and those whose demand is falling last.
TREND_PRIORITY = {"increasing": 0, "stable": 1, "decreasing": 2}
UNKNOWN_TREND_PRIORITY = len(TREND_PRIORITY)
ORDER_NUMBER_PREFIX = "RST"
SUBMITTED_STATUS = "Submitted"


class RestockingError(ValueError):
    """A restocking order that cannot be accepted as requested."""


class UnknownSkuError(RestockingError):
    """The order names a SKU that has no demand forecast."""


class BudgetExceededError(RestockingError):
    """The order costs more than the budget it was placed with."""


def to_cents(amount: float) -> int:
    """Convert dollars to whole cents, dropping any fraction of a cent.

    Goes through the float's shortest decimal form, so 0.29 gives 29 and not 28.
    """
    return int(Decimal(str(amount)) * CENTS_PER_DOLLAR)


def to_dollars(cents: int) -> float:
    return cents / CENTS_PER_DOLLAR


def demand_growth(forecast: dict) -> float:
    """Relative change from current to forecasted demand (0.5 means +50%)."""
    current = forecast["current_demand"]
    if current <= 0:
        # No current demand: any forecasted demand is the strongest possible growth.
        return float("inf") if forecast["forecasted_demand"] > 0 else 0.0
    return (forecast["forecasted_demand"] - current) / current


def rank_forecasts(forecasts: Iterable[dict]) -> List[dict]:
    """Order forecasts by trend, then by growth (highest first), then by SKU."""

    def priority(forecast: dict) -> Tuple[int, float, str]:
        trend_rank = TREND_PRIORITY.get(forecast["trend"].lower(), UNKNOWN_TREND_PRIORITY)
        return trend_rank, -demand_growth(forecast), forecast["item_sku"]

    return sorted(forecasts, key=priority)


def max_budget(forecasts: Iterable[dict]) -> int:
    """Cost of restocking every item to its forecasted demand, rounded up to BUDGET_STEP."""
    full_plan_cents = sum(
        to_cents(forecast["unit_cost"]) * forecast["forecasted_demand"] for forecast in forecasts
    )
    step_cents = BUDGET_STEP * CENTS_PER_DOLLAR
    steps = -(-full_plan_cents // step_cents)  # ceiling division on integers
    return steps * BUDGET_STEP


def allocate_restocking(forecasts: List[dict], budget: float) -> dict:
    """Recommend quantities to restock within a budget.

    Each item targets its forecasted demand. Items are filled greedily in rank order;
    an item that does not fit whole gets the quantity that fits, and later (cheaper)
    items are still considered with what is left.
    """
    budget_cents = to_cents(budget)
    remaining_cents = budget_cents
    lines = []
    for forecast in rank_forecasts(forecasts):
        unit_cents = to_cents(forecast["unit_cost"])
        target = forecast["forecasted_demand"]
        affordable = remaining_cents // unit_cents if unit_cents > 0 else target
        quantity = min(target, affordable)
        if quantity <= 0:
            continue
        line_cents = quantity * unit_cents
        remaining_cents -= line_cents
        lines.append(
            {
                "sku": forecast["item_sku"],
                "name": forecast["item_name"],
                "trend": forecast["trend"],
                "current_demand": forecast["current_demand"],
                "forecasted_demand": forecast["forecasted_demand"],
                "target_quantity": target,
                "unit_cost": forecast["unit_cost"],
                "quantity": quantity,
                "line_total": to_dollars(line_cents),
                "lead_time_days": forecast["lead_time_days"],
            }
        )
    return {
        "budget": budget,
        "max_budget": max_budget(forecasts),
        "total_cost": to_dollars(budget_cents - remaining_cents),
        "remaining": to_dollars(remaining_cents),
        "items": lines,
    }


def price_restocking_order(
    forecasts: List[dict], budget: float, requested: List[Tuple[str, int]]
) -> Tuple[List[dict], int]:
    """Price requested (sku, quantity) pairs from the forecasts, never from the client.

    Returns the priced lines and the total in cents. Raises UnknownSkuError or
    BudgetExceededError when the order cannot be accepted.
    """
    forecasts_by_sku = {forecast["item_sku"]: forecast for forecast in forecasts}
    lines = []
    total_cents = 0
    for sku, quantity in requested:
        forecast = forecasts_by_sku.get(sku)
        if forecast is None:
            message = f"Unknown SKU {sku}: no demand forecast to restock from"
            raise UnknownSkuError(message)
        line_cents = to_cents(forecast["unit_cost"]) * quantity
        total_cents += line_cents
        lines.append(
            {
                "sku": sku,
                "name": forecast["item_name"],
                "quantity": quantity,
                "unit_cost": forecast["unit_cost"],
                "line_total": to_dollars(line_cents),
                "lead_time_days": forecast["lead_time_days"],
            }
        )
    if total_cents > to_cents(budget):
        message = f"Order total ${to_dollars(total_cents):.2f} exceeds budget ${budget:.2f}"
        raise BudgetExceededError(message)
    return lines, total_cents


def build_restocking_order(
    sequence: int, budget: float, lines: List[dict], total_cents: int, submitted_at: datetime
) -> dict:
    """Assemble a submitted order; it arrives when its slowest line does."""
    lead_time_days = max(line["lead_time_days"] for line in lines)
    submitted_at = submitted_at.replace(microsecond=0)
    return {
        "id": str(sequence),
        "order_number": f"{ORDER_NUMBER_PREFIX}-{sequence:04d}",
        "budget": budget,
        "items": lines,
        "total_value": to_dollars(total_cents),
        "status": SUBMITTED_STATUS,
        "submitted_at": submitted_at.isoformat(),
        "lead_time_days": lead_time_days,
        # Full UTC datetime rather than a bare date: browsers parse "YYYY-MM-DD" as
        # UTC midnight and would show the previous day west of UTC.
        "expected_delivery": (submitted_at + timedelta(days=lead_time_days)).isoformat(),
    }
