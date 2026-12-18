import os
from datetime import datetime, timezone
from typing import Optional
from bson import ObjectId
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError
from pymongo.errors import DuplicateKeyError, WriteError

from .auth import create_token, current_user
from .db import COLLECTIONS, client, db, init_database, serialize, utc_now
from .schemas import (
    LoginPayload,
    ProductCreate,
    ProductUpdate,
    PurchaseOrderCreate,
    PurchaseReceivePayload,
    SalesOrderCreate,
    SalesOrderStatusUpdate,
    SupplierCreate,
    SupplierUpdate,
    TransactionDemoPayload,
    TransferPayload,
    WarehouseCreate,
    WarehouseStockCreate,
    WarehouseStockUpdate,
    WarehouseUpdate,
)
from .services.analytics import (
    get_best_selling_products,
    get_dashboard_summary,
    get_inventory_report,
    get_low_stock_report,
    get_monthly_sales_trends,
    get_optimization_suggestions,
    get_slow_moving_products,
    get_stock_by_warehouse,
    get_value_by_category,
    get_warehouse_surplus,
)
from .services.insights import (
    get_aggregation_demos,
    get_collections_overview,
    run_index_performance_demo,
    run_transaction_demo,
    run_validation_demo,
    seed_demo_data,
)
from .services.inventory import (
    cancel_purchase_order,
    create_purchase_order,
    create_sales_order,
    execute_transfer,
    receive_purchase_order,
    update_sales_order_status,
)

app = FastAPI(title=os.getenv("APP_NAME", "InventoryOps API"), version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

COLLECTION_SET = set(COLLECTIONS)
CREATE_MODELS = {
    "products": ProductCreate,
    "warehouses": WarehouseCreate,
    "suppliers": SupplierCreate,
    "warehouseStocks": WarehouseStockCreate,
}
UPDATE_MODELS = {
    "products": ProductUpdate,
    "warehouses": WarehouseUpdate,
    "suppliers": SupplierUpdate,
    "warehouseStocks": WarehouseStockUpdate,
}
DOMAIN_MANAGED_COLLECTIONS = {
    "stockMovements": "stockMovements is an append-only audit log and cannot be modified directly",
    "stockTransfers": "Use POST /api/transfers to execute transactional stock transfers",
    "salesOrders": "Use /api/sales-orders endpoints so inventory deductions and cancellations stay atomic",
    "purchaseOrders": "Use /api/purchase-orders endpoints so stock receiving stays atomic",
}


@app.on_event("startup")
def startup():
    try:
        client.admin.command("ping")
    except Exception as exc:
        print("MongoDB startup ping failed:", exc)
    try:
        report = init_database()
        if report.get("warnings"):
            print("Database init warnings:", report["warnings"])
    except Exception as exc:
        print("Database initialization pending/failed:", exc)


@app.get("/health")
def health():
    try:
        client.admin.command("ping")
        hello = client.admin.command("hello")
        return {
            "status": "healthy",
            "database": "connected",
            "replicaSet": hello.get("setName"),
            "isWritablePrimary": bool(hello.get("isWritablePrimary", False)),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database unavailable: {exc}")


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------

@app.post("/api/auth/login")
def login(payload: LoginPayload):
    username = os.getenv("ADMIN_USERNAME", "admin")
    password = os.getenv("ADMIN_PASSWORD", "InventoryOps123!")
    if payload.username != username or payload.password != password:
        raise HTTPException(status_code=401, detail="Incorrect username or password")
    return {
        "access_token": create_token(payload.username),
        "token_type": "bearer",
        "user": {"username": payload.username, "role": "admin"},
    }


@app.get("/api/auth/me")
def me(user=Depends(current_user)):
    return user


# ---------------------------------------------------------------------------
# Dashboard & Analytics Reports (Phase 7)
# ---------------------------------------------------------------------------

@app.get("/api/dashboard/summary")
def dashboard(user=Depends(current_user)):
    return get_dashboard_summary()


@app.get("/api/reports/inventory")
def report_inventory(
    warehouseId: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    user=Depends(current_user),
):
    return get_inventory_report(warehouse_id=warehouseId, category=category)


@app.get("/api/reports/stock-by-warehouse")
def report_stock_by_warehouse(user=Depends(current_user)):
    return get_stock_by_warehouse()


@app.get("/api/reports/value-by-category")
def report_value_by_category(
    warehouseId: Optional[str] = Query(default=None),
    user=Depends(current_user),
):
    return get_value_by_category(warehouse_id=warehouseId)


@app.get("/api/reports/best-selling")
def report_best_selling(
    startDate: Optional[str] = Query(default=None),
    endDate: Optional[str] = Query(default=None),
    warehouseId: Optional[str] = Query(default=None),
    limit: int = Query(default=10, ge=1, le=100),
    user=Depends(current_user),
):
    return get_best_selling_products(
        start_date=startDate, end_date=endDate, warehouse_id=warehouseId, limit=limit
    )


@app.get("/api/reports/slow-moving")
def report_slow_moving(
    days: int = Query(default=30, ge=1, le=3650),
    maxUnitsSold: int = Query(default=5, ge=0),
    category: Optional[str] = Query(default=None),
    user=Depends(current_user),
):
    return get_slow_moving_products(days=days, max_units_sold=maxUnitsSold, category=category)


@app.get("/api/reports/monthly-sales")
def report_monthly_sales(
    startDate: Optional[str] = Query(default=None),
    endDate: Optional[str] = Query(default=None),
    warehouseId: Optional[str] = Query(default=None),
    user=Depends(current_user),
):
    return get_monthly_sales_trends(
        start_date=startDate, end_date=endDate, warehouse_id=warehouseId
    )


@app.get("/api/reports/warehouse-surplus")
def report_warehouse_surplus(
    warehouseId: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    user=Depends(current_user),
):
    return get_warehouse_surplus(warehouse_id=warehouseId, category=category)


@app.get("/api/reports/low-stock")
def report_low_stock(
    warehouseId: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    user=Depends(current_user),
):
    return get_low_stock_report(warehouse_id=warehouseId, category=category)


# ---------------------------------------------------------------------------
# Stock Optimization (Phase 8)
# ---------------------------------------------------------------------------

@app.get("/api/optimization/suggestions")
def optimization_suggestions(user=Depends(current_user)):
    return get_optimization_suggestions()


# ---------------------------------------------------------------------------
# Database Insights (Phase 9)
# ---------------------------------------------------------------------------

@app.get("/api/insights/collections")
def insights_collections(user=Depends(current_user)):
    return get_collections_overview()


@app.get("/api/insights/aggregations")
def insights_aggregations(user=Depends(current_user)):
    return get_aggregation_demos()


@app.get("/api/insights/explain")
def insights_explain(user=Depends(current_user)):
    return run_index_performance_demo()


@app.post("/api/insights/validation-demo")
def insights_validation_demo(user=Depends(current_user)):
    return run_validation_demo()


@app.post("/api/insights/transaction-demo")
def insights_transaction_demo(payload: TransactionDemoPayload, user=Depends(current_user)):
    return run_transaction_demo(payload)


@app.post("/api/insights/seed-demo")
def insights_seed_demo(user=Depends(current_user)):
    return seed_demo_data()


# ---------------------------------------------------------------------------
# Domain Workflows: Sales Orders, Purchase Orders, Stock Transfers (Phases 4-6)
# ---------------------------------------------------------------------------

@app.get("/api/sales-orders")
def list_sales_orders(user=Depends(current_user)):
    return serialize(list(db.salesOrders.find().sort("orderDate", -1).limit(500)))


@app.post("/api/sales-orders")
def api_create_sales_order(payload: SalesOrderCreate, user=Depends(current_user)):
    return create_sales_order(payload)


@app.patch("/api/sales-orders/{order_id}/status")
def api_update_sales_order_status(
    order_id: str, payload: SalesOrderStatusUpdate, user=Depends(current_user)
):
    return update_sales_order_status(order_id, payload)


@app.get("/api/purchase-orders")
def list_purchase_orders(user=Depends(current_user)):
    return serialize(list(db.purchaseOrders.find().sort("orderDate", -1).limit(500)))


@app.post("/api/purchase-orders")
def api_create_purchase_order(payload: PurchaseOrderCreate, user=Depends(current_user)):
    return create_purchase_order(payload)


@app.post("/api/purchase-orders/{po_id}/receive")
def api_receive_purchase_order(
    po_id: str, payload: PurchaseReceivePayload, user=Depends(current_user)
):
    return receive_purchase_order(po_id, payload)


@app.patch("/api/purchase-orders/{po_id}/cancel")
def api_cancel_purchase_order(po_id: str, user=Depends(current_user)):
    return cancel_purchase_order(po_id)


@app.post("/api/transfers")
def create_transfer(payload: TransferPayload, user=Depends(current_user)):
    return execute_transfer(payload)


# ---------------------------------------------------------------------------
# Hardened Generic Collection CRUD (Phase 3)
# ---------------------------------------------------------------------------

def _validate_stock_references(warehouse_id: str, product_id: str):
    if not db.warehouses.find_one({"warehouseId": warehouse_id}):
        raise HTTPException(404, f"Warehouse '{warehouse_id}' not found")
    if not db.products.find_one({"productId": product_id}):
        raise HTTPException(404, f"Product '{product_id}' not found")


@app.get("/api/{collection}")
def list_collection(collection: str, user=Depends(current_user)):
    if collection not in COLLECTION_SET:
        raise HTTPException(404, "Unknown collection")
    sort_field = "date" if collection == "stockMovements" else "_id"
    return serialize(list(db[collection].find().sort(sort_field, -1).limit(500)))


@app.post("/api/{collection}")
def create_document(collection: str, payload: dict, user=Depends(current_user)):
    if collection not in COLLECTION_SET:
        raise HTTPException(404, "Unknown collection")
    if collection in DOMAIN_MANAGED_COLLECTIONS:
        raise HTTPException(405, DOMAIN_MANAGED_COLLECTIONS[collection])

    payload = {k: v for k, v in payload.items() if k not in ("id", "_id")}
    model_cls = CREATE_MODELS[collection]
    try:
        validated = model_cls.model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(400, exc.errors()[0].get("msg", "Invalid payload"))

    doc = validated.model_dump(exclude_none=True)
    if collection == "warehouseStocks":
        _validate_stock_references(doc["warehouseId"], doc["productId"])

    now = utc_now()
    doc["createdAt"] = now
    doc["updatedAt"] = now
    try:
        result = db[collection].insert_one(doc)
        return serialize(db[collection].find_one({"_id": result.inserted_id}))
    except DuplicateKeyError:
        raise HTTPException(409, f"Duplicate unique key in {collection}")
    except WriteError as exc:
        raise HTTPException(400, f"MongoDB schema validation failed: {exc}")


@app.put("/api/{collection}/{doc_id}")
def update_document(collection: str, doc_id: str, payload: dict, user=Depends(current_user)):
    if collection not in COLLECTION_SET:
        raise HTTPException(404, "Unknown collection")
    if collection in DOMAIN_MANAGED_COLLECTIONS:
        raise HTTPException(405, DOMAIN_MANAGED_COLLECTIONS[collection])
    try:
        oid = ObjectId(doc_id)
    except Exception:
        raise HTTPException(400, "Invalid document id")

    existing = db[collection].find_one({"_id": oid})
    if not existing:
        raise HTTPException(404, "Record not found")

    payload = {k: v for k, v in payload.items() if k not in ("id", "_id")}
    model_cls = UPDATE_MODELS[collection]
    try:
        validated = model_cls.model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(400, exc.errors()[0].get("msg", "Invalid payload"))

    updates = validated.model_dump(exclude_unset=True, exclude_none=True)
    if collection == "warehouseStocks":
        new_wh = updates.get("warehouseId", existing.get("warehouseId"))
        new_pid = updates.get("productId", existing.get("productId"))
        new_qty = updates.get("quantity", existing.get("quantity", 0))
        new_res = updates.get("reservedQty", existing.get("reservedQty", 0))
        if new_res > new_qty:
            raise HTTPException(400, "reservedQty cannot exceed quantity")
        _validate_stock_references(new_wh, new_pid)

    updates["updatedAt"] = utc_now()
    try:
        db[collection].update_one({"_id": oid}, {"$set": updates})
    except DuplicateKeyError:
        raise HTTPException(409, f"Duplicate unique key in {collection}")
    except WriteError as exc:
        raise HTTPException(400, f"MongoDB schema validation failed: {exc}")

    return serialize(db[collection].find_one({"_id": oid}))


@app.delete("/api/{collection}/{doc_id}")
def delete_document(collection: str, doc_id: str, user=Depends(current_user)):
    if collection not in COLLECTION_SET:
        raise HTTPException(404, "Unknown collection")
    if collection in DOMAIN_MANAGED_COLLECTIONS:
        raise HTTPException(405, DOMAIN_MANAGED_COLLECTIONS[collection])
    try:
        oid = ObjectId(doc_id)
    except Exception:
        raise HTTPException(400, "Invalid document id")
    result = db[collection].delete_one({"_id": oid})
    if not result.deleted_count:
        raise HTTPException(404, "Record not found")
    return {"ok": True}
