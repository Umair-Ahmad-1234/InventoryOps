import os

# Always isolate automated tests to a dedicated database, never inventoryops_db
os.environ["MONGO_DB_NAME"] = "inventoryops_pytest_db"
os.environ.setdefault("ADMIN_USERNAME", "admin")
os.environ.setdefault("ADMIN_PASSWORD", "InventoryOps123!")
os.environ.setdefault("JWT_SECRET", "pytest-isolated-secret-key")

import pytest
from fastapi.testclient import TestClient

from app.db import client as mongo_client, db as test_db, init_database
from app.main import app


def _cleanup_test_docs():
    """Remove only TEST-* prefixed documents inside inventoryops_pytest_db (non-destructive)."""
    assert test_db.name == "inventoryops_pytest_db"
    test_db.products.delete_many({"productId": {"$regex": "^TEST-"}})
    test_db.warehouses.delete_many({"warehouseId": {"$regex": "^TEST-"}})
    test_db.suppliers.delete_many({"supplierId": {"$regex": "^TEST-"}})
    test_db.warehouseStocks.delete_many({"warehouseId": {"$regex": "^TEST-"}})
    test_db.purchaseOrders.delete_many({"purchaseOrderId": {"$regex": "^TEST-"}})
    test_db.salesOrders.delete_many({"salesOrderId": {"$regex": "^TEST-"}})
    test_db.stockTransfers.delete_many({"fromWarehouseId": {"$regex": "^TEST-"}})
    test_db.stockMovements.delete_many({"warehouseId": {"$regex": "^TEST-"}})


@pytest.fixture(scope="session", autouse=True)
def setup_test_database():
    init_database(test_db)
    _cleanup_test_docs()
    yield
    _cleanup_test_docs()


@pytest.fixture(autouse=True)
def clean_between_tests():
    _cleanup_test_docs()
    yield
    _cleanup_test_docs()


@pytest.fixture(scope="session")
def api_client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def auth_headers(api_client):
    res = api_client.post(
        "/api/auth/login",
        json={
            "username": os.environ["ADMIN_USERNAME"],
            "password": os.environ["ADMIN_PASSWORD"],
        },
    )
    assert res.status_code == 200
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="session")
def replica_set_ready():
    hello = mongo_client.admin.command("hello")
    return bool(hello.get("setName")) and bool(hello.get("isWritablePrimary"))


@pytest.fixture
def seed_base_entities(api_client, auth_headers):
    p1 = api_client.post(
        "/api/products",
        headers=auth_headers,
        json={
            "productId": "TEST-P1",
            "sku": "TEST-SKU-1",
            "name": "Test Laptop",
            "category": "Electronics",
            "unitPrice": 1000.0,
            "reorderLevel": 10,
        },
    )
    assert p1.status_code == 200
    p2 = api_client.post(
        "/api/products",
        headers=auth_headers,
        json={
            "productId": "TEST-P2",
            "sku": "TEST-SKU-2",
            "name": "Test Mouse",
            "category": "Accessories",
            "unitPrice": 50.0,
            "reorderLevel": 5,
        },
    )
    assert p2.status_code == 200
    w1 = api_client.post(
        "/api/warehouses",
        headers=auth_headers,
        json={"warehouseId": "TEST-WH1", "name": "Test Lahore", "city": "Lahore", "capacity": 1000},
    )
    assert w1.status_code == 200
    w2 = api_client.post(
        "/api/warehouses",
        headers=auth_headers,
        json={"warehouseId": "TEST-WH2", "name": "Test Karachi", "city": "Karachi", "capacity": 1500},
    )
    assert w2.status_code == 200
    sup = api_client.post(
        "/api/suppliers",
        headers=auth_headers,
        json={"supplierId": "TEST-SUP1", "name": "Test Supplier", "contact": "sup@test.com", "leadTimeDays": 3},
    )
    assert sup.status_code == 200
    return {"p1": p1.json(), "p2": p2.json(), "w1": w1.json(), "w2": w2.json(), "sup": sup.json()}
