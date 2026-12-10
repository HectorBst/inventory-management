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
from datetime import UTC, datetime
from itertools import count

import pytest

import main

ALL_NEEDS_USD = 59378.20
PRIORITY_ORDER = ["WDG-001", "GSK-203", "FLT-405", "BRG-102", "SNR-420", "CTL-330", "VLV-506"]
NEVER_RECOMMENDED = ["MTR-304", "PSU-501"]


@pytest.fixture(autouse=True)
def empty_order_book(monkeypatch):
    """Orders and their numbering are kept in process memory: start every test from scratch."""
    main.restocking_orders.clear()
    monkeypatch.setattr(main, "_restocking_sequence", count(1))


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

    def test_unaffordable_priority_item_is_skipped_so_cheaper_ones_can_use_the_money(self, client):
        # 8 / 42.50 = 0 units of WDG-001, but GSK-203 (6.40) still fits once
        result = recommend(client, 8)

        assert [(i["sku"], i["quantity"], i["line_total"]) for i in result["items"]] == [("GSK-203", 1, 6.40)]
        assert result["remaining_budget"] == 1.60

    def test_budget_that_is_an_exact_multiple_of_the_unit_cost_buys_every_unit(self, client):
        # 19.2 // 6.4 is 2.0 in floating point although 19.2 is exactly three units
        result = recommend(client, 19.2)

        assert [(i["sku"], i["quantity"], i["line_total"]) for i in result["items"]] == [("GSK-203", 3, 19.20)]
        assert result["remaining_budget"] == 0

    def test_a_line_exposes_the_forecast_stock_and_price_of_its_item(self, client):
        line = recommend(client, 100)["items"][0]

        assert line == {
            "sku": "WDG-001", "name": "Industrial Widget Type A", "trend": "increasing",
            "current_demand": 300, "forecasted_demand": 450, "stock_on_hand": 0,
            "quantity_needed": 450, "quantity": 2, "unit_cost": 42.50, "line_total": 85.00,
            "lead_time_days": 14,
        }

    def test_omitting_the_budget_means_zero_and_still_reports_the_maximum(self, client):
        response = client.get("/api/restocking/recommendations")

        assert response.status_code == 200
        assert response.json()["items"] == []
        assert response.json()["max_budget"] == ALL_NEEDS_USD

    def test_item_without_a_lead_time_is_not_recommended(self, client, monkeypatch):
        # A missing lead time must not turn into "delivered today": it excludes the item, like a missing cost
        def forecast(sku, lead_time_days):
            return {
                "id": sku, "item_sku": sku, "item_name": sku, "current_demand": 100,
                "forecasted_demand": 200, "trend": "increasing", "period": "Next 30 days",
                "unit_cost": 1.0, "lead_time_days": lead_time_days,
            }

        monkeypatch.setattr(main, "demand_forecasts", [forecast("NO-LEAD", None), forecast("HAS-LEAD", 5)])

        assert [i["sku"] for i in recommend(client, 1000)["items"]] == ["HAS-LEAD"]

    def test_stock_is_added_up_across_warehouses(self, client, monkeypatch):
        monkeypatch.setattr(main, "demand_forecasts", [{
            "id": "x", "item_sku": "SPLIT-1", "item_name": "Split", "current_demand": 100,
            "forecasted_demand": 100, "trend": "stable", "period": "Next 30 days",
            "unit_cost": 1.0, "lead_time_days": 5,
        }])
        monkeypatch.setattr(main, "inventory_items", [
            {"sku": "SPLIT-1", "quantity_on_hand": 60, "warehouse": "Tokyo"},
            {"sku": "SPLIT-1", "quantity_on_hand": 30, "warehouse": "London"},
        ])

        line = recommend(client, 1000)["items"][0]

        assert (line["stock_on_hand"], line["quantity_needed"]) == (90, 10)

    @pytest.mark.parametrize("budget", ["-5", "abc"])
    def test_invalid_budget_is_rejected(self, client, budget):
        response = client.get(f"/api/restocking/recommendations?budget={budget}")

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

    def test_client_supplied_prices_are_ignored(self, client):
        payload = {"budget": 1000, "items": [{"sku": "WDG-001", "quantity": 10, "unit_cost": 0.01}]}

        order = client.post("/api/restocking/orders", json=payload).json()

        assert order["items"][0]["unit_cost"] == 42.50
        assert order["total_cost"] == 425.00

    @pytest.mark.parametrize(
        "items",
        [
            pytest.param([("WDG-001", 10), ("GSK-203", 20)], id="slowest-line-first"),
            pytest.param([("GSK-203", 20), ("WDG-001", 10)], id="slowest-line-last"),
        ],
    )
    def test_order_arrives_when_its_slowest_line_does(self, client, items):
        # WDG-001 takes 14 days, GSK-203 takes 7: whichever line comes first, the order takes 14
        assert submit(client, 1000, items).json()["lead_time_days"] == 14

    def test_order_is_dated_on_the_utc_calendar(self, client, monkeypatch):
        # 23:30 UTC: a server on any other time zone would already be on the next day
        monkeypatch.setattr(main, "_utc_now", lambda: datetime(2026, 12, 10, 23, 30, tzinfo=UTC))

        order = submit(client, 1000, [("WDG-001", 10)]).json()

        assert order["submitted_at"] == "2026-12-10T23:30:00+00:00"
        assert order["expected_delivery"] == "2026-12-24"

    def test_the_real_clock_is_timezone_aware_utc(self, client):
        # No pinned clock here: a naive local timestamp would carry no offset at all
        order = submit(client, 1000, [("WDG-001", 1)]).json()

        assert order["submitted_at"].endswith("+00:00")

    def test_orders_are_numbered_from_one_with_four_digits(self, client):
        numbers = [submit(client, 1000, [("WDG-001", 1)]).json()["order_number"] for _ in range(2)]

        assert numbers == ["RST-0001", "RST-0002"]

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

    def test_listing_does_not_depend_on_the_order_of_storage(self, client):
        submit(client, 1000, [("WDG-001", 1)])
        submit(client, 1000, [("WDG-001", 1)])
        main.restocking_orders.reverse()  # append order no longer matches the numbering

        numbers = [o["order_number"] for o in client.get("/api/restocking/orders").json()]

        assert numbers == ["RST-0002", "RST-0001"]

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


class TestBudgetBounds:
    """A budget must be a finite amount within a sane ceiling (no inf, NaN or astronomic values)."""

    @pytest.mark.parametrize("budget", ["inf", "Infinity", "nan", "1000000000.01", "1e308"])
    def test_recommendations_reject_a_non_finite_or_excessive_budget(self, client, budget):
        response = client.get(f"/api/restocking/recommendations?budget={budget}")

        assert response.status_code == 422

    def test_recommendations_accept_the_ceiling_itself(self, client):
        body = recommend(client, main.MAX_BUDGET_USD)

        assert body["total_cost"] == pytest.approx(ALL_NEEDS_USD)
        assert body["remaining_budget"] == pytest.approx(main.MAX_BUDGET_USD - ALL_NEEDS_USD)

    @pytest.mark.parametrize("budget", ["Infinity", "-Infinity", "NaN", "1e308", "1000000000.01"])
    def test_order_with_a_non_finite_or_excessive_budget_is_refused_and_not_stored(self, client, budget):
        # Raw JSON on purpose: Python's json encoder would refuse to build these literals for us.
        response = client.post(
            "/api/restocking/orders",
            content=f'{{"budget": {budget}, "items": [{{"sku": "WDG-001", "quantity": 1}}]}}',
            headers={"Content-Type": "application/json"},
        )

        assert response.status_code == 422
        assert response.json()["detail"]  # the error body itself must be valid JSON
        assert main.restocking_orders == []

    def test_order_with_too_many_lines_is_refused(self, client):
        items = [(f"SKU-{n:03d}", 1) for n in range(main.MAX_ORDER_LINES + 1)]

        assert submit(client, 1000, items).status_code == 422

    def test_order_with_an_oversized_sku_is_refused(self, client):
        assert submit(client, 1000, [("X" * (main.MAX_SKU_LENGTH + 1), 1)]).status_code == 422
