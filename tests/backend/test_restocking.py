"""
Tests for the restocking API endpoints (budget-based recommendations and orders).

Expected amounts come from the specification worked out by hand, not from the code:
each eligible forecast SKU needs (forecasted demand - stock on hand) units at its unit cost.

    WDG-001  450 x 42.50 = 19125.00   increasing, +50.0% demand
    GSK-203  600 x  6.40 =  3840.00   increasing, +20.0%
    FLT-405  950 x  9.80 =  9310.00   increasing, +18.75%
    BRG-102  152 x 18.75 =  2850.00   stable,     +1.33%
    SNR-420  182 x 31.50 =  5733.00   stable,     +1.11%
    CTL-330   96 x 112.00 = 10752.00  stable,     +1.05%
    VLV-506  121 x 64.20 =  7768.20   stable,     +0.83%
                            --------
    all needs                59378.20

Never recommended: MTR-304 (decreasing trend) and PSU-501 (420 in stock covers the 252 forecast).
Priority order: rising trends first, then stable ones, each by relative demand growth.
"""
from datetime import date, timedelta

import pytest

import main

ALL_NEEDS_USD = 59378.20
PRIORITY_ORDER = ["WDG-001", "GSK-203", "FLT-405", "BRG-102", "SNR-420", "CTL-330", "VLV-506"]
NEVER_RECOMMENDED = ["MTR-304", "PSU-501"]


@pytest.fixture(autouse=True)
def empty_order_book():
    """Orders are kept in process memory: start every test with none."""
    main.restocking_orders.clear()


def recommend(client, budget):
    response = client.get(f"/api/restocking/recommendations?budget={budget}")
    assert response.status_code == 200
    return response.json()


def submit(client, budget, items):
    return client.post(
        "/api/restocking/orders",
        json={"budget": budget, "items": [{"sku": sku, "quantity": qty} for sku, qty in items]},
    )


class TestDemandForecastCosts:
    """The forecast data must carry what restocking needs to price an order."""

    def test_every_forecast_has_a_unit_cost_and_a_lead_time(self, client):
        forecasts = client.get("/api/demand").json()

        assert len(forecasts) > 0
        assert all(f["unit_cost"] > 0 and f["lead_time_days"] > 0 for f in forecasts)


class TestRestockingRecommendations:
    """Test suite for GET /api/restocking/recommendations."""

    def test_zero_budget_recommends_nothing(self, client):
        result = recommend(client, 0)

        assert result["items"] == []
        assert result["total_cost"] == 0
        assert result["remaining_budget"] == 0

    def test_max_budget_is_the_cost_of_all_needs(self, client):
        assert recommend(client, 0)["max_budget"] == ALL_NEEDS_USD

    def test_budget_goes_to_the_highest_priority_item_first(self, client):
        # 500 / 42.50 = 11 units of WDG-001 (467.50), then 32.50 / 6.40 = 5 units of GSK-203 (32.00)
        result = recommend(client, 500)

        assert [(i["sku"], i["quantity"], i["line_total"]) for i in result["items"]] == [
            ("WDG-001", 11, 467.50),
            ("GSK-203", 5, 32.00),
        ]
        assert result["total_cost"] == 499.50
        assert result["remaining_budget"] == 0.50

    def test_budget_covering_every_need_recommends_all_items_in_priority_order(self, client):
        result = recommend(client, ALL_NEEDS_USD)

        assert [i["sku"] for i in result["items"]] == PRIORITY_ORDER
        assert all(i["quantity"] == i["quantity_needed"] for i in result["items"])
        assert result["total_cost"] == ALL_NEEDS_USD
        assert result["remaining_budget"] == 0

    @pytest.mark.parametrize("sku", NEVER_RECOMMENDED)
    def test_decreasing_or_already_stocked_items_are_never_recommended(self, client, sku):
        result = recommend(client, 1_000_000)

        assert sku not in [i["sku"] for i in result["items"]]

    def test_budget_below_the_cheapest_unit_recommends_nothing(self, client):
        # The cheapest unit is GSK-203 at 6.40
        result = recommend(client, 6.39)

        assert result["items"] == []
        assert result["remaining_budget"] == 6.39

    def test_lines_carry_the_lead_time_of_their_item(self, client):
        lead_times = {i["sku"]: i["lead_time_days"] for i in recommend(client, ALL_NEEDS_USD)["items"]}

        assert lead_times == {
            "WDG-001": 14, "GSK-203": 7, "FLT-405": 7, "BRG-102": 10,
            "SNR-420": 14, "CTL-330": 18, "VLV-506": 21,
        }

    @pytest.mark.parametrize("budget", [1, 50, 999.99, 25_000, 1_000_000])
    def test_spending_never_exceeds_the_budget(self, client, budget):
        result = recommend(client, budget)

        assert result["total_cost"] <= budget
        assert sum(i["line_total"] for i in result["items"]) == pytest.approx(result["total_cost"])
        assert result["total_cost"] + result["remaining_budget"] == pytest.approx(budget)

    def test_rising_trend_outranks_a_stable_item_with_higher_growth(self, client, monkeypatch):
        # With the real data every rising item also grows faster than every stable one, so the
        # trend rule is only visible with forged forecasts.
        def forecast(sku, forecasted_demand, trend):
            return {
                "id": sku, "item_sku": sku, "item_name": sku, "current_demand": 100,
                "forecasted_demand": forecasted_demand, "trend": trend,
                "period": "Next 30 days", "unit_cost": 1.0, "lead_time_days": 5,
            }

        monkeypatch.setattr(main, "demand_forecasts", [
            forecast("STABLE-FAST", 200, "stable"),
            forecast("RISING-SLOW", 110, "increasing"),
        ])

        assert [i["sku"] for i in recommend(client, 1000)["items"]] == ["RISING-SLOW", "STABLE-FAST"]

    def test_negative_budget_is_rejected(self, client):
        response = client.get("/api/restocking/recommendations?budget=-5")

        assert response.status_code == 422


class TestRestockingOrders:
    """Test suite for POST and GET /api/restocking/orders."""

    def test_submitted_order_is_priced_and_dated_by_the_server(self, client):
        response = submit(client, 1000, [("WDG-001", 10), ("GSK-203", 20)])

        assert response.status_code == 201
        order = response.json()
        assert order["status"] == "Submitted"
        assert order["order_number"].startswith("RST-")
        assert [(i["sku"], i["unit_cost"], i["line_total"]) for i in order["items"]] == [
            ("WDG-001", 42.50, 425.00),
            ("GSK-203", 6.40, 128.00),
        ]
        assert order["total_cost"] == 553.00
        # The order arrives when its slowest line does: WDG-001 takes 14 days, GSK-203 takes 7
        assert order["lead_time_days"] == 14
        submitted_on = date.fromisoformat(order["submitted_at"][:10])
        assert order["expected_delivery"] == (submitted_on + timedelta(days=14)).isoformat()

    def test_client_supplied_prices_are_ignored(self, client):
        payload = {"budget": 1000, "items": [{"sku": "WDG-001", "quantity": 10, "unit_cost": 0.01}]}

        order = client.post("/api/restocking/orders", json=payload).json()

        assert order["items"][0]["unit_cost"] == 42.50
        assert order["total_cost"] == 425.00

    def test_order_totalling_exactly_the_budget_is_accepted(self, client):
        assert submit(client, 425.00, [("WDG-001", 10)]).status_code == 201

    def test_budget_within_half_a_cent_below_the_total_is_accepted(self, client):
        # Half a cent of tolerance absorbs float noise in a budget typed by the user
        assert submit(client, 424.996, [("WDG-001", 10)]).status_code == 201

    def test_order_for_the_full_quantity_needed_is_accepted(self, client):
        # WDG-001 needs 450 units: 450 is the largest valid quantity, 451 is refused below
        assert submit(client, 19_125.00, [("WDG-001", 450)]).status_code == 201

    def test_no_orders_before_anything_is_submitted(self, client):
        assert client.get("/api/restocking/orders").json() == []

    def test_submitted_orders_are_listed_newest_first(self, client):
        first = submit(client, 1000, [("WDG-001", 1)]).json()
        second = submit(client, 1000, [("GSK-203", 1)]).json()

        listed = client.get("/api/restocking/orders").json()

        assert [o["id"] for o in listed] == [second["id"], first["id"]]
        assert first["order_number"] != second["order_number"]

    @pytest.mark.parametrize(
        ("budget", "items", "expected_status"),
        [
            pytest.param(100, [("WDG-001", 10)], 400, id="total-above-budget"),
            pytest.param(424.99, [("WDG-001", 10)], 400, id="one-cent-below-the-total"),
            pytest.param(99_999, [("MTR-304", 1)], 400, id="decreasing-trend-sku"),
            pytest.param(99_999, [("PSU-501", 1)], 400, id="sku-already-in-stock"),
            pytest.param(99_999, [("NOPE-000", 1)], 400, id="unknown-sku"),
            pytest.param(99_999, [("WDG-001", 451)], 400, id="quantity-above-need"),
            pytest.param(99_999, [("WDG-001", 1), ("WDG-001", 2)], 400, id="duplicate-sku"),
            pytest.param(10, [], 422, id="no-items"),
            pytest.param(99_999, [("WDG-001", 0)], 422, id="zero-quantity"),
            pytest.param(-1, [("WDG-001", 1)], 422, id="negative-budget"),
        ],
    )
    def test_invalid_order_is_refused_and_not_stored(self, client, budget, items, expected_status):
        response = submit(client, budget, items)

        assert response.status_code == expected_status
        assert "detail" in response.json()
        assert client.get("/api/restocking/orders").json() == []
