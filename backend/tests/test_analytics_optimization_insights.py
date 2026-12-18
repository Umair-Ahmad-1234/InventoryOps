import pytest


def test_reports_optimization_and_insights(
    api_client, auth_headers, seed_base_entities, replica_set_ready
):
    if not replica_set_ready:
        pytest.skip("Replica set required for transactional setup in analytics test")

    # Setup stock:
    # TEST-WH1 TEST-P1: qty=60, res=5 -> avail=55 (> threshold 20 -> surplus=35)
    # TEST-WH2 TEST-P1: qty=8, res=2 -> avail=6 (<= reorder 10 -> low stock, solvable by transfer!)
    # TEST-WH1 TEST-P2: qty=3, res=0 -> avail=3 (<= reorder 5 -> low stock, needs purchase!)
    for rec in (
        {"warehouseId": "TEST-WH1", "productId": "TEST-P1", "quantity": 60, "reservedQty": 5},
        {"warehouseId": "TEST-WH2", "productId": "TEST-P1", "quantity": 8, "reservedQty": 2},
        {"warehouseId": "TEST-WH1", "productId": "TEST-P2", "quantity": 3, "reservedQty": 0},
    ):
        assert api_client.post("/api/warehouseStocks", headers=auth_headers, json=rec).status_code == 200

    # Create a completed sale so best-selling, slow-moving, and monthly trends have real data
    sale = api_client.post(
        "/api/sales-orders",
        headers=auth_headers,
        json={
            "salesOrderId": "TEST-SO-ANALYTICS",
            "warehouseId": "TEST-WH1",
            "items": [{"productId": "TEST-P1", "qty": 10}],
            "orderDate": "2026-10-12T12:00:00Z",
        },
    )
    assert sale.status_code == 200
    # After sale: WH1 P1 qty=50, avail=45, surplus=25

    # Dashboard summary
    dash = api_client.get("/api/dashboard/summary", headers=auth_headers).json()
    assert dash["lowStockCount"] == 2
    assert dash["productCount"] == 2

    # Stock by warehouse
    by_wh = api_client.get("/api/reports/stock-by-warehouse", headers=auth_headers).json()
    assert by_wh["grandTotalUnits"] == 50 + 8 + 3
    assert by_wh["grandTotalValue"] == 58 * 1000.0 + 3 * 50.0

    # Value by category
    by_cat = api_client.get("/api/reports/value-by-category", headers=auth_headers).json()
    cats = {r["category"]: r["totalValue"] for r in by_cat["rows"]}
    assert cats["Electronics"] == 58000.0
    assert cats["Accessories"] == 150.0

    # Best selling
    best = api_client.get("/api/reports/best-selling", headers=auth_headers).json()
    assert best["rows"][0]["productId"] == "TEST-P1"
    assert best["rows"][0]["unitsSold"] == 10
    assert best["rows"][0]["revenue"] == 10000.0

    # Slow moving (P2 has 0 sales)
    slow = api_client.get("/api/reports/slow-moving?days=90&maxUnitsSold=5", headers=auth_headers).json()
    assert any(r["productId"] == "TEST-P2" and r["velocityStatus"] == "no-sales" for r in slow["rows"])

    # Monthly sales trends ($dateTrunc)
    monthly = api_client.get("/api/reports/monthly-sales", headers=auth_headers).json()
    assert any(r["month"] == "2026-10" and r["revenue"] == 10000.0 for r in monthly["rows"])

    # Surplus
    surplus = api_client.get("/api/reports/warehouse-surplus", headers=auth_headers).json()
    assert len(surplus["rows"]) == 1
    assert surplus["rows"][0]["surplusQty"] == 25

    # Low stock
    low = api_client.get("/api/reports/low-stock", headers=auth_headers).json()
    assert low["totalLowStock"] == 2

    # Optimization
    opt = api_client.get("/api/optimization/suggestions", headers=auth_headers).json()
    assert len(opt["transferRecommendations"]) == 1
    assert opt["transferRecommendations"][0]["fromWarehouseId"] == "TEST-WH1"
    assert opt["transferRecommendations"][0]["toWarehouseId"] == "TEST-WH2"
    assert len(opt["purchaseRecommendations"]) == 1
    assert opt["purchaseRecommendations"][0]["productId"] == "TEST-P2"
    assert opt["purchaseRecommendations"][0]["supplierId"] == "TEST-SUP1"

    # Database Insights endpoints
    cols = api_client.get("/api/insights/collections", headers=auth_headers).json()
    assert len(cols["collections"]) == 8
    assert cols["replicaSet"]["transactionsSupported"] is True

    aggs = api_client.get("/api/insights/aggregations", headers=auth_headers).json()
    assert len(aggs["demos"]) == 4

    exp = api_client.get("/api/insights/explain", headers=auth_headers).json()
    assert exp["benchmarks"][0]["indexed"]["scanStage"] == "IXSCAN"
    assert exp["benchmarks"][0]["nonIndexed"]["scanStage"] == "COLLSCAN"

    val = api_client.post("/api/insights/validation-demo", headers=auth_headers).json()
    assert val["validTest"]["accepted"] is True
    assert val["invalidTest"]["rejected"] is True
    assert val["invalidTest"]["errorCode"] == 121

    tx_c = api_client.post("/api/insights/transaction-demo", headers=auth_headers, json={"mode": "commit", "qty": 5}).json()
    assert tx_c["committed"] is True and tx_c["integrityVerified"] is True

    tx_r = api_client.post("/api/insights/transaction-demo", headers=auth_headers, json={"mode": "rollback", "qty": 5}).json()
    assert tx_r["rolledBack"] is True and tx_r["integrityVerified"] is True
