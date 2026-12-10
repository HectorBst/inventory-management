"""
Tests for budget-based restocking: allocation rule and API endpoints.

Expected amounts come from the feature spec or are computed by hand in comments,
never copied from the code's output.
"""
from datetime import UTC, datetime, timedelta

import pytest

from mock_data import demand_forecasts
from restocking import (
    BudgetExceededError,
    UnknownSkuError,
    allocate_restocking,
    build_restocking_order,
    max_budget,
    price_restocking_order,
)


def make_forecast(sku, unit_cost, forecasted_demand, trend="stable", current_demand=None, lead_time_days=7):
    """Fictional forecast; current demand defaults to the forecast (zero growth)."""
    return {
        "id": sku,
        "item_sku": sku,
        "item_name": f"Item {sku}",
        "current_demand": forecasted_demand if current_demand is None else current_demand,
        "forecasted_demand": forecasted_demand,
        "trend": trend,
        "period": "Next 30 days",
        "unit_cost": unit_cost,
        "lead_time_days": lead_time_days,
    }


def quantities(plan):
    return {item["sku"]: item["quantity"] for item in plan["items"]}


def skus(plan):
    return [item["sku"] for item in plan["items"]]


class TestAllocateRestocking:
    """Allocation rule: rank by trend then growth, fill the budget greedily."""

    def test_zero_budget_recommends_nothing(self):
        plan = allocate_restocking([make_forecast("A", 10.0, 5)], 0)

        assert plan["items"] == []
        assert plan["total_cost"] == 0
        assert plan["remaining"] == 0

    def test_budget_covering_the_plan_restocks_every_target(self):
        # Plan cost: 5 x 10.00 + 4 x 2.50 = 60.00
        forecasts = [make_forecast("A", 10.0, 5), make_forecast("B", 2.5, 4)]

        plan = allocate_restocking(forecasts, 60)

        assert quantities(plan) == {"A": 5, "B": 4}
        assert plan["total_cost"] == 60
        assert plan["remaining"] == 0

    def test_budget_above_the_plan_keeps_the_surplus(self):
        forecasts = [make_forecast("A", 10.0, 5), make_forecast("B", 2.5, 4)]

        plan = allocate_restocking(forecasts, 100)

        assert plan["budget"] == 100
        assert plan["total_cost"] == 60
        assert plan["remaining"] == 40

    def test_rising_demand_comes_first_then_stable_then_declining(self):
        forecasts = [
            make_forecast("UNK", 1.0, 1, trend="seasonal"),
            make_forecast("DEC", 1.0, 1, trend="decreasing", current_demand=2),
            make_forecast("STB", 1.0, 1, trend="stable"),
            make_forecast("INC", 1.0, 2, trend="Increasing", current_demand=1),
        ]

        plan = allocate_restocking(forecasts, 100)

        assert skus(plan) == ["INC", "STB", "DEC", "UNK"]

    def test_higher_growth_comes_first_within_a_trend(self):
        forecasts = [
            make_forecast("LOW", 1.0, 110, trend="increasing", current_demand=100),
            make_forecast("HIGH", 1.0, 150, trend="increasing", current_demand=100),
        ]

        plan = allocate_restocking(forecasts, 1000)

        assert skus(plan) == ["HIGH", "LOW"]

    def test_ties_are_broken_by_sku(self):
        forecasts = [make_forecast("B-2", 1.0, 10), make_forecast("A-1", 1.0, 10)]

        plan = allocate_restocking(forecasts, 1000)

        assert skus(plan) == ["A-1", "B-2"]

    def test_zero_current_demand_ranks_first_within_its_trend(self):
        forecasts = [
            make_forecast("OLD", 1.0, 200, trend="increasing", current_demand=100),
            make_forecast("NEW", 1.0, 10, trend="increasing", current_demand=0),
        ]

        plan = allocate_restocking(forecasts, 1000)

        assert skus(plan) == ["NEW", "OLD"]

    def test_partial_item_does_not_stop_cheaper_items(self):
        # 250.00 buys 2 x 100.00 of EXP (target 3), and the 50.00 left covers 10 x 1.00 of CHEAP
        forecasts = [
            make_forecast("EXP", 100.0, 3, trend="increasing", current_demand=1),
            make_forecast("CHEAP", 1.0, 10),
        ]

        plan = allocate_restocking(forecasts, 250)

        assert quantities(plan) == {"EXP": 2, "CHEAP": 10}
        assert plan["total_cost"] == 210
        assert plan["remaining"] == 40

    def test_item_that_does_not_fit_at_all_is_left_out(self):
        forecasts = [
            make_forecast("EXP", 100.0, 1, trend="increasing", current_demand=0),
            make_forecast("CHEAP", 1.0, 10),
        ]

        plan = allocate_restocking(forecasts, 50)

        assert quantities(plan) == {"CHEAP": 10}

    @pytest.mark.parametrize(
        ("unit_cost", "budget", "expected_quantity"),
        [(0.1, 0.3, 3), (18.99, 37.98, 2), (0.29, 0.58, 2)],
        ids=["dime", "power-supply", "float-below-cents"],
    )
    def test_budget_is_split_in_exact_cents(self, unit_cost, budget, expected_quantity):
        plan = allocate_restocking([make_forecast("A", unit_cost, 100)], budget)

        assert quantities(plan) == {"A": expected_quantity}
        assert plan["remaining"] == 0

    @pytest.mark.parametrize("budget", range(0, 78_001, 500))
    def test_plan_never_exceeds_budget_nor_targets(self, budget):
        plan = allocate_restocking(demand_forecasts, budget)

        assert plan["total_cost"] <= budget
        assert all(item["quantity"] <= item["target_quantity"] for item in plan["items"])


class TestMaxBudget:
    """The slider's upper bound: full plan cost rounded up to a 500 step."""

    @pytest.mark.parametrize(
        ("unit_cost", "forecasted_demand", "expected"),
        [(10.0, 5, 500), (10.0, 100, 1000), (10.01, 100, 1500)],
        ids=["below-one-step", "exactly-two-steps", "one-cent-over"],
    )
    def test_full_plan_cost_rounds_up_to_the_slider_step(self, unit_cost, forecasted_demand, expected):
        assert max_budget([make_forecast("A", unit_cost, forecasted_demand)]) == expected


class TestPriceRestockingOrder:
    """Order pricing comes from forecasts, never from the client."""

    def test_order_lines_are_priced_from_forecasts(self):
        forecasts = [make_forecast("A", 18.99, 100, lead_time_days=14)]

        lines, total_cents = price_restocking_order(forecasts, 100, [("A", 3)])

        assert lines == [
            {"sku": "A", "name": "Item A", "quantity": 3, "unit_cost": 18.99, "line_total": 56.97, "lead_time_days": 14}
        ]
        assert total_cents == 5697

    def test_order_exactly_at_budget_is_accepted(self):
        _, total_cents = price_restocking_order([make_forecast("A", 18.99, 100)], 37.98, [("A", 2)])

        assert total_cents == 3798

    def test_unknown_sku_is_rejected(self):
        with pytest.raises(UnknownSkuError):
            price_restocking_order([make_forecast("A", 1.0, 10)], 100, [("ZZZ", 1)])

    def test_order_over_budget_is_rejected(self):
        with pytest.raises(BudgetExceededError):
            price_restocking_order([make_forecast("A", 18.99, 10)], 37.97, [("A", 2)])


class TestBuildRestockingOrder:
    def test_order_arrives_with_its_slowest_line(self):
        submitted_at = datetime(2026, 1, 15, 9, 30, 0, 123456, tzinfo=UTC)
        lines = [{"lead_time_days": 7}, {"lead_time_days": 21}]

        order = build_restocking_order(7, 500, lines, 12345, submitted_at)

        assert order["order_number"] == "RST-0007"
        assert order["status"] == "Submitted"
        assert order["total_value"] == 123.45
        assert order["lead_time_days"] == 21
        assert order["submitted_at"] == "2026-01-15T09:30:00+00:00"
        # 15 January + 21 days = 5 February
        assert order["expected_delivery"] == "2026-02-05T09:30:00+00:00"


class TestRestockingEndpoints:
    """API endpoints under /api/restocking."""

    def test_demand_forecasts_carry_restocking_fields(self, client):
        response = client.get("/api/demand")
        assert response.status_code == 200

        for forecast in response.json():
            assert isinstance(forecast["unit_cost"], (int, float))
            assert forecast["unit_cost"] > 0
            assert isinstance(forecast["lead_time_days"], int)
            assert forecast["lead_time_days"] >= 1

    def test_shared_sku_costs_the_same_as_in_inventory(self, client):
        inventory = {item["sku"]: item for item in client.get("/api/inventory").json()}
        forecasts = {forecast["item_sku"]: forecast for forecast in client.get("/api/demand").json()}

        assert forecasts["PSU-501"]["unit_cost"] == inventory["PSU-501"]["unit_cost"]

    def test_get_recommendations_structure(self, client):
        response = client.get("/api/restocking/recommendations?budget=39000")
        assert response.status_code == 200

        data = response.json()
        for key in ("budget", "max_budget", "total_cost", "remaining", "items"):
            assert key in data
        first_item = data["items"][0]
        for key in (
            "sku", "name", "trend", "current_demand", "forecasted_demand",
            "target_quantity", "unit_cost", "quantity", "line_total", "lead_time_days",
        ):
            assert key in first_item

    def test_max_budget_is_the_full_plan_rounded_up_to_500(self, client):
        # Full plan by hand: 5625 + 3648 + 2250 + 14700 + 8455 + 7865 + 4785.48 + 16289 + 13920 = 77537.48
        data = client.get("/api/restocking/recommendations").json()

        assert data["max_budget"] == 78000

    def test_half_budget_fills_rising_demand_and_leaves_declining_out(self, client):
        # By hand, 39000: increasing 16330, BRG-102 3648, SNR-420 16289 -> 2733 left;
        # CTL-330 18 x 145 = 2610, VLV-506 1 x 65, PSU-501 3 x 18.99 -> 1.03 left; MTR-304 none.
        data = client.get("/api/restocking/recommendations?budget=39000").json()

        assert [item["sku"] for item in data["items"]] == [
            "WDG-001", "GSK-203", "FLT-405", "BRG-102", "SNR-420", "CTL-330", "VLV-506", "PSU-501",
        ]
        assert quantities(data)["CTL-330"] == 18
        assert abs(data["total_cost"] - 38998.97) < 0.01
        assert abs(data["remaining"] - 1.03) < 0.01

    def test_recommendations_without_budget_are_empty(self, client):
        data = client.get("/api/restocking/recommendations").json()

        assert data["budget"] == 0
        assert data["items"] == []

    @pytest.mark.parametrize("budget", ["-1", "inf", "nan", "abc"])
    def test_invalid_budget_is_rejected(self, client, budget):
        response = client.get(f"/api/restocking/recommendations?budget={budget}")

        assert response.status_code == 422

    def test_place_order_prices_lines_on_the_server(self, client):
        payload = {
            "budget": 1000,
            "items": [
                {"sku": "PSU-501", "quantity": 2, "unit_cost": 0.01},
                {"sku": "SNR-420", "quantity": 1},
            ],
        }

        response = client.post("/api/restocking/orders", json=payload)

        assert response.status_code == 201
        order = response.json()
        assert order["order_number"] == "RST-0001"
        assert order["status"] == "Submitted"
        assert [line["unit_cost"] for line in order["items"]] == [18.99, 89.5]
        # 2 x 18.99 + 1 x 89.50 = 127.48
        assert abs(order["total_value"] - 127.48) < 0.01

    def test_order_lead_time_is_its_slowest_line(self, client):
        # PSU-501 ships in 14 days, SNR-420 in 21
        payload = {"budget": 1000, "items": [{"sku": "PSU-501", "quantity": 1}, {"sku": "SNR-420", "quantity": 1}]}

        order = client.post("/api/restocking/orders", json=payload).json()

        submitted_at = datetime.fromisoformat(order["submitted_at"])
        expected_delivery = datetime.fromisoformat(order["expected_delivery"])
        assert order["lead_time_days"] == 21
        assert submitted_at.utcoffset() == timedelta(0)
        assert expected_delivery - submitted_at == timedelta(days=21)

    def test_unknown_sku_returns_400(self, client):
        payload = {"budget": 1000, "items": [{"sku": "NOPE-000", "quantity": 1}]}

        response = client.post("/api/restocking/orders", json=payload)

        assert response.status_code == 400
        assert "NOPE-000" in response.json()["detail"]

    def test_order_over_budget_returns_400(self, client):
        payload = {"budget": 10, "items": [{"sku": "PSU-501", "quantity": 1}]}

        response = client.post("/api/restocking/orders", json=payload)

        assert response.status_code == 400
        assert "exceeds budget" in response.json()["detail"]

    @pytest.mark.parametrize(
        "payload",
        [
            {"budget": 1000, "items": [{"sku": "PSU-501", "quantity": 1}, {"sku": "PSU-501", "quantity": 2}]},
            {"budget": 1000, "items": [{"sku": "PSU-501", "quantity": 0}]},
            {"budget": 1000, "items": [{"sku": "PSU-501", "quantity": -1}]},
            {"budget": 1000, "items": []},
            {"budget": -1, "items": [{"sku": "PSU-501", "quantity": 1}]},
            {"items": [{"sku": "PSU-501", "quantity": 1}]},
        ],
        ids=["duplicate-sku", "zero-quantity", "negative-quantity", "no-items", "negative-budget", "missing-budget"],
    )
    def test_invalid_order_is_rejected(self, client, payload):
        response = client.post("/api/restocking/orders", json=payload)

        assert response.status_code == 422

    def test_infinite_budget_in_order_is_rejected(self, client):
        body = '{"budget": Infinity, "items": [{"sku": "PSU-501", "quantity": 1}]}'

        response = client.post(
            "/api/restocking/orders", content=body, headers={"Content-Type": "application/json"}
        )

        assert response.status_code == 422

    def test_submitted_orders_start_empty(self, client):
        response = client.get("/api/restocking/orders")

        assert response.status_code == 200
        assert response.json() == []

    def test_submitted_orders_are_listed_newest_first(self, client):
        payload = {"budget": 1000, "items": [{"sku": "PSU-501", "quantity": 1}]}
        client.post("/api/restocking/orders", json=payload)
        client.post("/api/restocking/orders", json=payload)

        orders = client.get("/api/restocking/orders").json()

        assert [order["order_number"] for order in orders] == ["RST-0002", "RST-0001"]

    def test_order_leaves_historical_orders_and_dashboard_unchanged(self, client):
        orders_before = client.get("/api/orders").json()
        summary_before = client.get("/api/dashboard/summary").json()

        client.post("/api/restocking/orders", json={"budget": 1000, "items": [{"sku": "PSU-501", "quantity": 1}]})

        assert len(client.get("/api/orders").json()) == len(orders_before)
        assert client.get("/api/dashboard/summary").json() == summary_before
