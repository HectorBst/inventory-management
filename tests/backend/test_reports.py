"""
Tests for the reports API endpoints: they must honour the same filters as the rest of the app
(warehouse, category, status, month), because the Reports page sits under the global filter bar.

Expected counts come from counting server/data/orders.json by hand (250 orders):
    warehouse: Tokyo 88, London 90, San Francisco 72
    category:  Sensors 112
    status:    Delivered 150
    months:    2025-01 18, 2025-02 20, 2025-03 24; Q2 = 19 + 27 + 18 = 64
"""
import pytest

QUARTERLY = "/api/reports/quarterly"
MONTHLY = "/api/reports/monthly-trends"


def quarterly(client, query=""):
    response = client.get(f"{QUARTERLY}?{query}")
    assert response.status_code == 200
    return response.json()


def monthly(client, query=""):
    response = client.get(f"{MONTHLY}?{query}")
    assert response.status_code == 200
    return response.json()


def total_orders(rows, field):
    return sum(row[field] for row in rows)


class TestQuarterlyReportFilters:
    """Test suite for GET /api/reports/quarterly filters."""

    def test_unfiltered_report_covers_every_order(self, client):
        assert total_orders(quarterly(client), "total_orders") == 250

    @pytest.mark.parametrize(("warehouse", "expected"), [("Tokyo", 88), ("London", 90), ("San Francisco", 72)])
    def test_warehouse_filter_keeps_only_that_warehouse(self, client, warehouse, expected):
        assert total_orders(quarterly(client, f"warehouse={warehouse}"), "total_orders") == expected

    def test_category_filter_is_case_insensitive(self, client):
        assert total_orders(quarterly(client, "category=sensors"), "total_orders") == 112

    def test_status_filter_keeps_only_that_status(self, client):
        rows = quarterly(client, "status=Delivered")

        assert total_orders(rows, "total_orders") == 150
        assert all(row["fulfillment_rate"] == 100 for row in rows)

    def test_single_month_leaves_only_its_quarter(self, client):
        rows = quarterly(client, "month=2025-03")

        assert [(row["quarter"], row["total_orders"]) for row in rows] == [("Q1-2025", 24)]

    def test_quarter_filter_leaves_only_that_quarter(self, client):
        rows = quarterly(client, "month=Q2-2025")

        assert [(row["quarter"], row["total_orders"]) for row in rows] == [("Q2-2025", 64)]

    def test_all_means_no_filter(self, client):
        filtered = quarterly(client, "warehouse=all&category=all&status=all&month=all")

        assert filtered == quarterly(client)

    def test_filters_combine_like_the_orders_endpoint(self, client):
        query = "warehouse=Tokyo&status=Delivered&month=Q3-2025"
        expected = len(client.get(f"/api/orders?{query}").json())

        assert total_orders(quarterly(client, query), "total_orders") == expected
        assert expected > 0

    def test_filters_matching_nothing_give_an_empty_report(self, client):
        assert quarterly(client, "warehouse=Atlantis") == []


class TestMonthlyTrendsFilters:
    """Test suite for GET /api/reports/monthly-trends filters."""

    def test_unfiltered_trends_cover_every_order(self, client):
        assert total_orders(monthly(client), "order_count") == 250

    def test_warehouse_filter_keeps_only_that_warehouse(self, client):
        assert total_orders(monthly(client, "warehouse=Tokyo"), "order_count") == 88

    def test_quarter_filter_leaves_only_its_three_months(self, client):
        rows = monthly(client, "month=Q1-2025")

        assert [(row["month"], row["order_count"]) for row in rows] == [
            ("2025-01", 18), ("2025-02", 20), ("2025-03", 24),
        ]

    def test_filters_matching_nothing_give_an_empty_report(self, client):
        assert monthly(client, "category=Nothing") == []

    @pytest.mark.parametrize("query", ["", "warehouse=London", "status=Shipped&category=Sensors"])
    def test_revenue_matches_the_quarterly_report_under_the_same_filters(self, client, query):
        quarterly_revenue = total_orders(quarterly(client, query), "total_revenue")
        monthly_revenue = total_orders(monthly(client, query), "revenue")

        assert monthly_revenue == pytest.approx(quarterly_revenue)
