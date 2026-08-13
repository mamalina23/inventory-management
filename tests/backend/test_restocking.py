"""
Tests for restocking API endpoints (recommendations, order creation, order listing).
"""
import pytest


class TestRestockingRecommendations:
    """Test suite for GET /api/restocking/recommendations."""

    def test_zero_budget_returns_no_items(self, client):
        """Test that a zero budget recommends nothing."""
        response = client.get("/api/restocking/recommendations?budget=0")
        assert response.status_code == 200

        data = response.json()
        assert data["items"] == []
        assert data["total_recommended_cost"] == 0
        assert data["remaining_budget"] == 0

    def test_negative_budget_rejected(self, client):
        """Test that a negative budget returns 400."""
        response = client.get("/api/restocking/recommendations?budget=-100")
        assert response.status_code == 400

        data = response.json()
        assert "detail" in data

    def test_large_budget_returns_all_candidates_at_full_quantity(self, client):
        """Test that a budget large enough to cover every shortfall returns every candidate in full."""
        response = client.get("/api/restocking/recommendations?budget=200000")
        assert response.status_code == 200

        data = response.json()
        items = data["items"]
        assert len(items) == 6

        # Sorted by shortfall descending
        shortfalls = [item["shortfall"] for item in items]
        assert shortfalls == sorted(shortfalls, reverse=True)

        # Every item is recommended at its full shortfall quantity
        for item in items:
            assert item["recommended_quantity"] == item["shortfall"]
            assert item["line_cost"] == round(item["recommended_quantity"] * item["unit_cost"], 2)

        assert data["total_recommended_cost"] == pytest.approx(83815.0, abs=0.01)
        assert data["remaining_budget"] == pytest.approx(200000 - 83815.0, abs=0.01)

    def test_only_positive_shortfall_items_are_candidates(self, client):
        """Test that stable/decreasing-demand items (no shortfall) never appear."""
        response = client.get("/api/restocking/recommendations?budget=200000")
        data = response.json()

        skus = [item["sku"] for item in data["items"]]
        never_candidates = ["PCB-001", "MCU-401", "PRX-204", "PWM-404", "DRV-405", "PSU-501", "SPR-602"]
        for sku in never_candidates:
            assert sku not in skus

    def test_partial_budget_fills_greedily_and_continues_past_unaffordable_item(self, client):
        """Test the full-fit-else-partial-then-continue-scanning algorithm at a specific budget."""
        response = client.get("/api/restocking/recommendations?budget=20000")
        assert response.status_code == 200

        data = response.json()
        items = {item["sku"]: item for item in data["items"]}

        # TMP-201 (largest shortfall, 175 units @ $89.50) fits fully within $20,000
        assert "TMP-201" in items
        assert items["TMP-201"]["recommended_quantity"] == 175
        assert items["TMP-201"]["line_cost"] == pytest.approx(15662.5, abs=0.01)

        # PSU-508 (next largest shortfall, 55 units @ $185.50) doesn't fully fit in the
        # remaining $4337.50, so only a partial quantity (floor(4337.5 / 185.5) = 23) is taken
        assert "PSU-508" in items
        assert items["PSU-508"]["recommended_quantity"] == 23
        assert items["PSU-508"]["line_cost"] == pytest.approx(4266.5, abs=0.01)

        # No further items fit the remaining budget ($71.00 is less than any other unit cost)
        assert len(items) == 2

        assert data["total_recommended_cost"] == pytest.approx(19929.0, abs=0.01)
        assert data["remaining_budget"] == pytest.approx(71.0, abs=0.01)

    def test_recommendations_filtered_by_warehouse(self, client):
        """Test that the warehouse filter narrows candidates to that warehouse only."""
        response = client.get("/api/restocking/recommendations?budget=200000&warehouse=London")
        assert response.status_code == 200

        data = response.json()
        skus = [item["sku"] for item in data["items"]]
        assert skus == ["TMP-201", "HMD-202", "STP-303"]

        for item in data["items"]:
            assert item["warehouse"] == "London"

    def test_recommendations_filtered_by_category(self, client):
        """Test that the category filter narrows candidates to that category only."""
        response = client.get("/api/restocking/recommendations?budget=200000&category=Sensors")
        assert response.status_code == 200

        data = response.json()
        skus = [item["sku"] for item in data["items"]]
        assert skus == ["TMP-201", "HMD-202"]

        for item in data["items"]:
            assert item["category"].lower() == "sensors"


class TestRestockingOrders:
    """Test suite for POST/GET /api/restocking/orders."""

    def _sample_order_payload(self):
        return {
            "budget": 20000,
            "items": [
                {"sku": "TMP-201", "name": "Temperature Sensor Module", "quantity": 175, "unit_cost": 89.5, "line_cost": 15662.5},
                {"sku": "PSU-508", "name": "Battery Backup Power Supply", "quantity": 23, "unit_cost": 185.5, "line_cost": 4266.5},
            ],
            "warehouse": "London",
            "category": None,
        }

    def test_create_restocking_order(self, client):
        """Test submitting a restocking order returns 201 with a valid lead time and totals."""
        response = client.post("/api/restocking/orders", json=self._sample_order_payload())
        assert response.status_code == 201

        order = response.json()
        assert "id" in order
        assert order["total_cost"] == pytest.approx(19929.0, abs=0.01)
        assert 7 <= order["lead_time_days"] <= 14

        order_date = order["order_date"]
        expected_delivery = order["expected_delivery"]
        assert "T" in order_date
        assert "T" in expected_delivery
        assert expected_delivery > order_date

    def test_create_restocking_order_requires_items(self, client):
        """Test that an empty items list is rejected."""
        payload = self._sample_order_payload()
        payload["items"] = []

        response = client.post("/api/restocking/orders", json=payload)
        assert response.status_code == 400

        data = response.json()
        assert "detail" in data

    def test_submitted_order_appears_in_order_list(self, client):
        """Test that a created order shows up in a subsequent GET (state is in-memory/shared across the test run)."""
        create_response = client.post("/api/restocking/orders", json=self._sample_order_payload())
        assert create_response.status_code == 201
        created_id = create_response.json()["id"]

        list_response = client.get("/api/restocking/orders")
        assert list_response.status_code == 200

        data = list_response.json()
        assert isinstance(data, list)
        assert any(order["id"] == created_id for order in data)
