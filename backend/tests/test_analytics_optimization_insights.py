def test_reports_optimization_and_simplified_insights(
    api_client, auth_headers, seed_base_entities
):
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

    # Simplified Database Insights (Summary + Execution Status + Collection Explorer only)
    cols_res = api_client.get("/api/insights/collections", headers=auth_headers)
    assert cols_res.status_code == 200
    cols = cols_res.json()
    assert len(cols["collections"]) == 8
    assert cols["summary"]["mode"] == "standalone"
    assert cols["summary"]["status"] == "connected"
    assert cols["summary"]["validatedCollections"] == 8
    assert "replicaSet" not in cols

    exp_res = api_client.get("/api/insights/explain", headers=auth_headers)
    assert exp_res.status_code == 200
    exp = exp_res.json()
    assert exp["benchmarks"][0]["indexed"]["scanStage"] == "IXSCAN"
    assert exp["benchmarks"][0]["nonIndexed"]["scanStage"] == "COLLSCAN"

    # Removed demo endpoints must no longer be registered or accessible
    from app.main import app

    registered_paths = {getattr(r, "path", "") for r in app.routes}
    for removed in (
        "/api/insights/aggregations",
        "/api/insights/validation-demo",
        "/api/insights/transaction-demo",
        "/api/insights/seed-demo",
    ):
        assert removed not in registered_paths

    assert api_client.get("/api/insights/aggregations", headers=auth_headers).status_code in (404, 405)
    assert api_client.post("/api/insights/validation-demo", headers=auth_headers).status_code in (404, 405)
    assert api_client.post("/api/insights/transaction-demo", headers=auth_headers, json={"mode": "commit"}).status_code in (404, 405)
    assert api_client.post("/api/insights/seed-demo", headers=auth_headers).status_code in (404, 405)
