import pytest
from pymongo.errors import WriteError

from app.db import COLLECTIONS, db as test_db


def test_all_eight_collections_have_validators_and_indexes():
    infos = {c["name"]: c.get("options", {}) for c in test_db.list_collections()}
    for name in COLLECTIONS:
        validator = infos.get(name, {}).get("validator", {})
        assert "$jsonSchema" in validator, f"Missing $jsonSchema validator on {name}"

    assert "sku_1" in test_db.products.index_information()
    assert "productId_1" in test_db.products.index_information()
    assert "warehouseId_1" in test_db.warehouses.index_information()
    assert "supplierId_1" in test_db.suppliers.index_information()
    assert "warehouseId_1_productId_1" in test_db.warehouseStocks.index_information()
    assert "productId_1_date_-1" in test_db.stockMovements.index_information()
    assert "transferId_1" in test_db.stockTransfers.index_information()


def test_mongodb_json_schema_rejects_negative_stock():
    with pytest.raises(WriteError) as exc_info:
        test_db.warehouseStocks.insert_one(
            {"warehouseId": "TEST-WH1", "productId": "TEST-P1", "quantity": -10, "reservedQty": 0}
        )
    assert exc_info.value.code == 121


def test_product_crud_and_duplicate_checks(api_client, auth_headers):
    create = api_client.post(
        "/api/products",
        headers=auth_headers,
        json={
            "productId": "TEST-CRUD-1",
            "sku": "TEST-CRUD-SKU",
            "name": "Monitor",
            "category": "Electronics",
            "unitPrice": 350.0,
            "reorderLevel": 4,
        },
    )
    assert create.status_code == 200
    doc_id = create.json()["id"]

    # Duplicate productId -> 409
    dup = api_client.post(
        "/api/products",
        headers=auth_headers,
        json={"productId": "TEST-CRUD-1", "name": "Duplicate"},
    )
    assert dup.status_code == 409

    # Negative unitPrice -> 400
    neg = api_client.post(
        "/api/products",
        headers=auth_headers,
        json={"productId": "TEST-CRUD-NEG", "name": "Bad", "unitPrice": -10},
    )
    assert neg.status_code == 400

    # Update
    upd = api_client.put(
        f"/api/products/{doc_id}",
        headers=auth_headers,
        json={"unitPrice": 399.5},
    )
    assert upd.status_code == 200
    assert upd.json()["unitPrice"] == 399.5

    # Read back
    listing = api_client.get("/api/products", headers=auth_headers)
    assert any(p["productId"] == "TEST-CRUD-1" and p["unitPrice"] == 399.5 for p in listing.json())

    # Delete
    deleted = api_client.delete(f"/api/products/{doc_id}", headers=auth_headers)
    assert deleted.status_code == 200


def test_warehouse_and_supplier_crud(api_client, auth_headers):
    # Warehouse CRUD
    w_create = api_client.post(
        "/api/warehouses",
        headers=auth_headers,
        json={"warehouseId": "TEST-WH-CRUD", "name": "Islamabad Hub", "city": "Islamabad", "capacity": 800},
    )
    assert w_create.status_code == 200
    w_id = w_create.json()["id"]

    w_upd = api_client.put(
        f"/api/warehouses/{w_id}",
        headers=auth_headers,
        json={"capacity": 950},
    )
    assert w_upd.status_code == 200
    assert w_upd.json()["capacity"] == 950

    w_list = api_client.get("/api/warehouses", headers=auth_headers)
    assert any(w["warehouseId"] == "TEST-WH-CRUD" and w["capacity"] == 950 for w in w_list.json())
    assert api_client.delete(f"/api/warehouses/{w_id}", headers=auth_headers).status_code == 200

    # Supplier CRUD
    s_create = api_client.post(
        "/api/suppliers",
        headers=auth_headers,
        json={"supplierId": "TEST-SUP-CRUD", "name": "Fast Logistics", "contact": "ops@fast.test", "leadTimeDays": 5},
    )
    assert s_create.status_code == 200
    s_id = s_create.json()["id"]

    s_upd = api_client.put(
        f"/api/suppliers/{s_id}",
        headers=auth_headers,
        json={"leadTimeDays": 2},
    )
    assert s_upd.status_code == 200
    assert s_upd.json()["leadTimeDays"] == 2

    s_list = api_client.get("/api/suppliers", headers=auth_headers)
    assert any(s["supplierId"] == "TEST-SUP-CRUD" and s["leadTimeDays"] == 2 for s in s_list.json())
    assert api_client.delete(f"/api/suppliers/{s_id}", headers=auth_headers).status_code == 200


def test_warehouse_stock_validation_and_references(api_client, auth_headers, seed_base_entities):
    # Invalid warehouse reference -> 404
    bad_ref = api_client.post(
        "/api/warehouseStocks",
        headers=auth_headers,
        json={"warehouseId": "NONEXISTENT", "productId": "TEST-P1", "quantity": 10, "reservedQty": 0},
    )
    assert bad_ref.status_code == 404

    # reservedQty > quantity -> 400
    bad_res = api_client.post(
        "/api/warehouseStocks",
        headers=auth_headers,
        json={"warehouseId": "TEST-WH1", "productId": "TEST-P1", "quantity": 5, "reservedQty": 10},
    )
    assert bad_res.status_code == 400

    # Valid stock
    ok = api_client.post(
        "/api/warehouseStocks",
        headers=auth_headers,
        json={"warehouseId": "TEST-WH1", "productId": "TEST-P1", "quantity": 20, "reservedQty": 5},
    )
    assert ok.status_code == 200

    # Duplicate compound key -> 409
    dup = api_client.post(
        "/api/warehouseStocks",
        headers=auth_headers,
        json={"warehouseId": "TEST-WH1", "productId": "TEST-P1", "quantity": 10, "reservedQty": 0},
    )
    assert dup.status_code == 409


def test_domain_managed_collections_protected_on_generic_crud(api_client, auth_headers):
    for col in ("stockMovements", "stockTransfers", "salesOrders", "purchaseOrders"):
        res = api_client.post(f"/api/{col}", headers=auth_headers, json={"foo": "bar"})
        assert res.status_code == 405

    assert api_client.get("/api/unknownCollection", headers=auth_headers).status_code == 404
    assert api_client.delete("/api/products/invalid-oid", headers=auth_headers).status_code == 400
