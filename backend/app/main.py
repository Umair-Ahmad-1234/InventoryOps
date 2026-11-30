import os
from datetime import datetime, timezone
from typing import Any
from bson import ObjectId
from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError
from .db import db, client, init_indexes
from .auth import create_token, current_user

app = FastAPI(title=os.getenv("APP_NAME", "InventoryOps API"), version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

COLLECTIONS = {"products", "warehouses", "suppliers", "salesOrders", "purchaseOrders", "stockTransfers", "warehouseStocks", "stockMovements"}

def serialize(doc):
    if isinstance(doc, list): return [serialize(x) for x in doc]
    if isinstance(doc, dict):
        return {("id" if k == "_id" else k): serialize(v) for k, v in doc.items()}
    if isinstance(doc, ObjectId): return str(doc)
    return doc

class LoginPayload(BaseModel):
    username: str
    password: str

class TransferPayload(BaseModel):
    fromWarehouseId: str
    toWarehouseId: str
    items: list[dict[str, Any]] = Field(min_length=1)
    notes: str = ""

@app.on_event("startup")
def startup():
    try: client.admin.command("ping")
    except Exception as exc: print("MongoDB startup ping failed:", exc)
    try: init_indexes()
    except Exception as exc: print("Index setup pending/failed:", exc)

@app.get("/health")
def health():
    try:
        client.admin.command("ping")
        return {"status": "healthy", "database": "connected", "timestamp": datetime.now(timezone.utc).isoformat()}
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Database unavailable: {e}")

@app.post("/api/auth/login")
def login(payload: LoginPayload):
    username = os.getenv("ADMIN_USERNAME", "admin")
    password = os.getenv("ADMIN_PASSWORD", "InventoryOps123!")
    if payload.username != username or payload.password != password:
        raise HTTPException(status_code=401, detail="Incorrect username or password")
    return {"access_token": create_token(payload.username), "token_type": "bearer", "user": {"username": payload.username, "role": "admin"}}

@app.get("/api/auth/me")
def me(user=Depends(current_user)): return user

@app.get("/api/dashboard/summary")
def dashboard(user=Depends(current_user)):
    product_count = db.products.count_documents({})
    warehouse_count = db.warehouses.count_documents({})
    supplier_count = db.suppliers.count_documents({})
    low_stock = list(db.warehouseStocks.aggregate([
        {"$addFields": {"available": {"$subtract": ["$quantity", {"$ifNull": ["$reservedQty", 0]}]}}},
        {"$lookup": {"from": "products", "localField": "productId", "foreignField": "productId", "as": "product"}},
        {"$unwind": {"path": "$product", "preserveNullAndEmptyArrays": True}},
        {"$match": {"$expr": {"$lte": ["$available", {"$ifNull": ["$product.reorderLevel", 0]}]}}},
        {"$limit": 10}
    ]))
    return {"productCount": product_count, "warehouseCount": warehouse_count, "supplierCount": supplier_count, "lowStockCount": len(low_stock), "lowStockItems": serialize(low_stock), "recentMovements": serialize(list(db.stockMovements.find().sort("date", -1).limit(8)))}

@app.get("/api/reports/inventory")
def inventory_report(user=Depends(current_user)):
    pipeline = [
        {"$lookup": {"from": "products", "localField": "productId", "foreignField": "productId", "as": "product"}},
        {"$unwind": {"path": "$product", "preserveNullAndEmptyArrays": True}},
        {"$lookup": {"from": "warehouses", "localField": "warehouseId", "foreignField": "warehouseId", "as": "warehouse"}},
        {"$unwind": {"path": "$warehouse", "preserveNullAndEmptyArrays": True}},
        {"$addFields": {"available": {"$subtract": ["$quantity", {"$ifNull": ["$reservedQty", 0]}]}, "inventoryValue": {"$multiply": ["$quantity", {"$ifNull": ["$product.unitPrice", 0]}]}}},
        {"$project": {"_id": 0, "productId": 1, "productName": "$product.name", "warehouseId": 1, "warehouseName": "$warehouse.name", "quantity": 1, "reservedQty": 1, "available": 1, "unitPrice": "$product.unitPrice", "inventoryValue": 1, "reorderLevel": "$product.reorderLevel"}}
    ]
    rows = list(db.warehouseStocks.aggregate(pipeline))
    return {"rows": rows, "totalItems": len(rows), "totalValue": sum(x.get("inventoryValue", 0) or 0 for x in rows)}

@app.get("/api/{collection}")
def list_collection(collection: str, user=Depends(current_user)):
    if collection not in COLLECTIONS: raise HTTPException(404, "Unknown collection")
    return serialize(list(db[collection].find().sort("_id", -1).limit(500)))

@app.post("/api/{collection}")
def create_document(collection: str, payload: dict, user=Depends(current_user)):
    if collection not in COLLECTIONS: raise HTTPException(404, "Unknown collection")
    payload.pop("id", None); payload.pop("_id", None)
    payload.setdefault("createdAt", datetime.now(timezone.utc).isoformat())
    try:
        result = db[collection].insert_one(payload)
        return serialize(db[collection].find_one({"_id": result.inserted_id}))
    except DuplicateKeyError: raise HTTPException(409, "Duplicate SKU or warehouse-product stock record")

@app.put("/api/{collection}/{doc_id}")
def update_document(collection: str, doc_id: str, payload: dict, user=Depends(current_user)):
    if collection not in COLLECTIONS: raise HTTPException(404, "Unknown collection")
    payload.pop("id", None); payload.pop("_id", None)
    try: oid = ObjectId(doc_id)
    except Exception: raise HTTPException(400, "Invalid document id")
    result = db[collection].update_one({"_id": oid}, {"$set": payload})
    if result.matched_count == 0: raise HTTPException(404, "Record not found")
    return serialize(db[collection].find_one({"_id": oid}))

@app.delete("/api/{collection}/{doc_id}")
def delete_document(collection: str, doc_id: str, user=Depends(current_user)):
    if collection not in COLLECTIONS: raise HTTPException(404, "Unknown collection")
    try: oid = ObjectId(doc_id)
    except Exception: raise HTTPException(400, "Invalid document id")
    result = db[collection].delete_one({"_id": oid})
    if not result.deleted_count: raise HTTPException(404, "Record not found")
    return {"ok": True}

@app.post("/api/transfers")
def create_transfer(payload: TransferPayload, user=Depends(current_user)):
    if payload.fromWarehouseId == payload.toWarehouseId: raise HTTPException(400, "Source and destination warehouses must differ")
    transfer_id = "TR-" + datetime.now().strftime("%y%m%d%H%M%S")
    now = datetime.now(timezone.utc).isoformat()
    try:
        with client.start_session() as session:
            with session.start_transaction():
                for item in payload.items:
                    product_id = str(item.get("productId", "")); qty = int(item.get("qty", 0))
                    if not product_id or qty <= 0: raise HTTPException(400, "Each item needs productId and positive qty")
                    src = db.warehouseStocks.find_one({"warehouseId": payload.fromWarehouseId, "productId": product_id}, session=session)
                    if not src or int(src.get("quantity", 0))-int(src.get("reservedQty", 0)) < qty: raise HTTPException(400, f"Insufficient available stock for {product_id}")
                    db.warehouseStocks.update_one({"_id": src["_id"]}, {"$inc": {"quantity": -qty}}, session=session)
                    dst = db.warehouseStocks.find_one({"warehouseId": payload.toWarehouseId, "productId": product_id}, session=session)
                    if dst: db.warehouseStocks.update_one({"_id": dst["_id"]}, {"$inc": {"quantity": qty}}, session=session)
                    else: db.warehouseStocks.insert_one({"warehouseId": payload.toWarehouseId, "productId": product_id, "quantity": qty, "reservedQty": 0, "updatedAt": now}, session=session)
                    db.stockMovements.insert_many([
                        {"movementId": transfer_id+"-OUT-"+product_id, "warehouseId": payload.fromWarehouseId, "productId": product_id, "changeQty": -qty, "reason": "transfer-out", "referenceId": transfer_id, "date": now},
                        {"movementId": transfer_id+"-IN-"+product_id, "warehouseId": payload.toWarehouseId, "productId": product_id, "changeQty": qty, "reason": "transfer-in", "referenceId": transfer_id, "date": now}], session=session)
                db.stockTransfers.insert_one({"transferId": transfer_id, "fromWarehouseId": payload.fromWarehouseId, "toWarehouseId": payload.toWarehouseId, "items": payload.items, "status": "completed", "transferDate": now, "notes": payload.notes}, session=session)
        return {"transferId": transfer_id, "status": "completed"}
    except HTTPException: raise
    except Exception as e: raise HTTPException(500, f"Transfer failed; transaction rolled back. Verify Mongo replica set: {e}")
