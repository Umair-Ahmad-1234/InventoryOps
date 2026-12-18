import pytest
from fastapi import HTTPException

from app.db import client as mongo_client, db as test_db
from app.schemas import TransferItem, TransferPayload
from app.services.inventory import execute_transfer


def test_purchase_order_partial_full_and_duplicate_receive(
    api_client, auth_headers, seed_base_entities, replica_set_ready
):
    if not replica_set_ready:
        pytest.skip("Replica set required for transactional purchase receiving")

    # Initial stock = 10
    assert (
        api_client.post(
            "/api/warehouseStocks",
            headers=auth_headers,
            json={"warehouseId": "TEST-WH1", "productId": "TEST-P1", "quantity": 10, "reservedQty": 0},
        ).status_code
        == 200
    )

    # Create PO for 20 units -> stock must stay 10
    po = api_client.post(
        "/api/purchase-orders",
        headers=auth_headers,
        json={
            "purchaseOrderId": "TEST-PO-1",
            "supplierId": "TEST-SUP1",
            "warehouseId": "TEST-WH1",
            "items": [{"productId": "TEST-P1", "qty": 20, "unitCost": 800.0}],
        },
    )
    assert po.status_code == 200
    assert po.json()["status"] == "ordered"
    assert test_db.warehouseStocks.find_one({"warehouseId": "TEST-WH1", "productId": "TEST-P1"})["quantity"] == 10

    # Partial receive 7 units
    part = api_client.post(
        "/api/purchase-orders/TEST-PO-1/receive",
        headers=auth_headers,
        json={"items": [{"productId": "TEST-P1", "qty": 7}]},
    )
    assert part.status_code == 200
    assert part.json()["status"] == "partially_received"
    assert test_db.warehouseStocks.find_one({"warehouseId": "TEST-WH1", "productId": "TEST-P1"})["quantity"] == 17

    # Over-receive rejected (only 13 remaining)
    over = api_client.post(
        "/api/purchase-orders/TEST-PO-1/receive",
        headers=auth_headers,
        json={"items": [{"productId": "TEST-P1", "qty": 15}]},
    )
    assert over.status_code == 400

    # Receive remaining 13 (omitting items receives all outstanding)
    full = api_client.post("/api/purchase-orders/TEST-PO-1/receive", headers=auth_headers, json={})
    assert full.status_code == 200
    assert full.json()["status"] == "received"
    assert test_db.warehouseStocks.find_one({"warehouseId": "TEST-WH1", "productId": "TEST-P1"})["quantity"] == 30

    # Duplicate receive prevented
    dup = api_client.post("/api/purchase-orders/TEST-PO-1/receive", headers=auth_headers, json={})
    assert dup.status_code == 400

    # Movements logged
    assert test_db.stockMovements.count_documents({"referenceId": "TEST-PO-1", "reason": "purchase-receive"}) == 2


def test_sales_order_atomic_deduction_rollback_and_cancellation(
    api_client, auth_headers, seed_base_entities, replica_set_ready
):
    if not replica_set_ready:
        pytest.skip("Replica set required for transactional sales orders")

    api_client.post(
        "/api/warehouseStocks",
        headers=auth_headers,
        json={"warehouseId": "TEST-WH1", "productId": "TEST-P1", "quantity": 20, "reservedQty": 5},
    )
    api_client.post(
        "/api/warehouseStocks",
        headers=auth_headers,
        json={"warehouseId": "TEST-WH1", "productId": "TEST-P2", "quantity": 3, "reservedQty": 0},
    )

    # Multi-item sale where 2nd item fails -> 1st item must roll back cleanly
    fail_sale = api_client.post(
        "/api/sales-orders",
        headers=auth_headers,
        json={
            "salesOrderId": "TEST-SO-FAIL",
            "warehouseId": "TEST-WH1",
            "items": [{"productId": "TEST-P1", "qty": 5}, {"productId": "TEST-P2", "qty": 10}],
        },
    )
    assert fail_sale.status_code == 400
    assert test_db.warehouseStocks.find_one({"warehouseId": "TEST-WH1", "productId": "TEST-P1"})["quantity"] == 20
    assert test_db.salesOrders.find_one({"salesOrderId": "TEST-SO-FAIL"}) is None

    # Valid sale respecting available stock (15 available for P1, 3 for P2)
    ok_sale = api_client.post(
        "/api/sales-orders",
        headers=auth_headers,
        json={
            "salesOrderId": "TEST-SO-1",
            "warehouseId": "TEST-WH1",
            "items": [{"productId": "TEST-P1", "qty": 6}, {"productId": "TEST-P2", "qty": 2}],
        },
    )
    assert ok_sale.status_code == 200
    assert ok_sale.json()["totalAmount"] == 6100.0
    assert test_db.warehouseStocks.find_one({"warehouseId": "TEST-WH1", "productId": "TEST-P1"})["quantity"] == 14
    assert test_db.warehouseStocks.find_one({"warehouseId": "TEST-WH1", "productId": "TEST-P2"})["quantity"] == 1
    assert test_db.stockMovements.count_documents({"referenceId": "TEST-SO-1", "reason": "sale"}) == 2

    # Cancel restores stock atomically once
    cancel = api_client.patch(
        "/api/sales-orders/TEST-SO-1/status",
        headers=auth_headers,
        json={"status": "cancelled"},
    )
    assert cancel.status_code == 200
    assert cancel.json()["stockRestored"] is True
    assert test_db.warehouseStocks.find_one({"warehouseId": "TEST-WH1", "productId": "TEST-P1"})["quantity"] == 20
    assert test_db.warehouseStocks.find_one({"warehouseId": "TEST-WH1", "productId": "TEST-P2"})["quantity"] == 3

    # Cannot transition out of cancelled
    reopen = api_client.patch(
        "/api/sales-orders/TEST-SO-1/status",
        headers=auth_headers,
        json={"status": "completed"},
    )
    assert reopen.status_code == 400


def test_stock_transfer_commit_and_rollback(
    api_client, auth_headers, seed_base_entities, replica_set_ready
):
    if not replica_set_ready:
        pytest.skip("Replica set required for transactional stock transfers")

    api_client.post(
        "/api/warehouseStocks",
        headers=auth_headers,
        json={"warehouseId": "TEST-WH1", "productId": "TEST-P1", "quantity": 40, "reservedQty": 5},
    )
    api_client.post(
        "/api/warehouseStocks",
        headers=auth_headers,
        json={"warehouseId": "TEST-WH2", "productId": "TEST-P1", "quantity": 5, "reservedQty": 0},
    )

    # Same warehouse rejected
    same = api_client.post(
        "/api/transfers",
        headers=auth_headers,
        json={
            "fromWarehouseId": "TEST-WH1",
            "toWarehouseId": "TEST-WH1",
            "items": [{"productId": "TEST-P1", "qty": 5}],
        },
    )
    assert same.status_code == 400

    # Commit transfer of 10 units
    ok = api_client.post(
        "/api/transfers",
        headers=auth_headers,
        json={
            "fromWarehouseId": "TEST-WH1",
            "toWarehouseId": "TEST-WH2",
            "items": [{"productId": "TEST-P1", "qty": 10}],
            "notes": "Pytest rebalance",
        },
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["status"] == "completed"
    assert body["stockSnapshots"][0]["sourceBefore"] == 40
    assert body["stockSnapshots"][0]["sourceAfter"] == 30
    assert body["stockSnapshots"][0]["destinationBefore"] == 5
    assert body["stockSnapshots"][0]["destinationAfter"] == 15
    assert test_db.stockMovements.count_documents({"referenceId": body["transferId"]}) == 2

    # Simulated mid-transaction rollback preserves exact state
    mv_before = test_db.stockMovements.count_documents({})
    tr_before = test_db.stockTransfers.count_documents({})
    with pytest.raises(HTTPException) as exc_info:
        execute_transfer(
            TransferPayload(
                fromWarehouseId="TEST-WH1",
                toWarehouseId="TEST-WH2",
                items=[TransferItem(productId="TEST-P1", qty=8)],
            ),
            active_db=test_db,
            active_client=mongo_client,
            simulate_failure=True,
        )
    assert exc_info.value.status_code == 500
    assert test_db.warehouseStocks.find_one({"warehouseId": "TEST-WH1", "productId": "TEST-P1"})["quantity"] == 30
    assert test_db.warehouseStocks.find_one({"warehouseId": "TEST-WH2", "productId": "TEST-P1"})["quantity"] == 15
    assert test_db.stockMovements.count_documents({}) == mv_before
    assert test_db.stockTransfers.count_documents({}) == tr_before
