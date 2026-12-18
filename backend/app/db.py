import os
from datetime import datetime, timezone
from bson import ObjectId
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.errors import CollectionInvalid, OperationFailure

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/inventoryops_db?replicaSet=rs0")
DB_NAME = os.getenv("MONGO_DB_NAME", "inventoryops_db")

client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
db = client[DB_NAME]

COLLECTIONS = [
    "products",
    "warehouses",
    "warehouseStocks",
    "suppliers",
    "purchaseOrders",
    "salesOrders",
    "stockTransfers",
    "stockMovements",
]

NUMBER_TYPES = ["int", "long", "double", "decimal"]
DATE_TYPES = ["date", "string"]

COLLECTION_SCHEMAS = {
    "products": {
        "bsonType": "object",
        "required": ["productId", "name"],
        "properties": {
            "productId": {"bsonType": "string", "minLength": 1},
            "sku": {"bsonType": "string", "minLength": 1},
            "name": {"bsonType": "string", "minLength": 1},
            "category": {"bsonType": "string"},
            "unitPrice": {"bsonType": NUMBER_TYPES, "minimum": 0},
            "reorderLevel": {"bsonType": NUMBER_TYPES, "minimum": 0},
            "createdAt": {"bsonType": DATE_TYPES},
            "updatedAt": {"bsonType": DATE_TYPES},
        },
    },
    "warehouses": {
        "bsonType": "object",
        "required": ["warehouseId", "name"],
        "properties": {
            "warehouseId": {"bsonType": "string", "minLength": 1},
            "name": {"bsonType": "string", "minLength": 1},
            "city": {"bsonType": "string"},
            "location": {"bsonType": "string"},
            "capacity": {"bsonType": NUMBER_TYPES, "minimum": 0},
            "createdAt": {"bsonType": DATE_TYPES},
            "updatedAt": {"bsonType": DATE_TYPES},
        },
    },
    "warehouseStocks": {
        "bsonType": "object",
        "required": ["warehouseId", "productId", "quantity"],
        "properties": {
            "warehouseId": {"bsonType": "string", "minLength": 1},
            "productId": {"bsonType": "string", "minLength": 1},
            "quantity": {"bsonType": NUMBER_TYPES, "minimum": 0},
            "reservedQty": {"bsonType": NUMBER_TYPES, "minimum": 0},
            "createdAt": {"bsonType": DATE_TYPES},
            "updatedAt": {"bsonType": DATE_TYPES},
        },
    },
    "suppliers": {
        "bsonType": "object",
        "required": ["supplierId", "name"],
        "properties": {
            "supplierId": {"bsonType": "string", "minLength": 1},
            "name": {"bsonType": "string", "minLength": 1},
            "contact": {"bsonType": "string"},
            "leadTimeDays": {"bsonType": NUMBER_TYPES, "minimum": 0},
            "createdAt": {"bsonType": DATE_TYPES},
            "updatedAt": {"bsonType": DATE_TYPES},
        },
    },
    "purchaseOrders": {
        "bsonType": "object",
        "required": ["purchaseOrderId", "supplierId", "warehouseId", "items", "status", "orderDate"],
        "properties": {
            "purchaseOrderId": {"bsonType": "string", "minLength": 1},
            "supplierId": {"bsonType": "string", "minLength": 1},
            "warehouseId": {"bsonType": "string", "minLength": 1},
            "status": {
                "enum": ["pending", "ordered", "partially_received", "received", "cancelled"]
            },
            "orderDate": {"bsonType": DATE_TYPES},
            "expectedDeliveryDate": {"bsonType": ["date", "string", "null"]},
            "receivedDate": {"bsonType": ["date", "string", "null"]},
            "totalCost": {"bsonType": NUMBER_TYPES, "minimum": 0},
            "notes": {"bsonType": "string"},
            "items": {
                "bsonType": "array",
                "minItems": 1,
                "items": {
                    "bsonType": "object",
                    "required": ["productId", "qty"],
                    "properties": {
                        "productId": {"bsonType": "string", "minLength": 1},
                        "qty": {"bsonType": NUMBER_TYPES, "minimum": 1},
                        "unitCost": {"bsonType": NUMBER_TYPES, "minimum": 0},
                        "receivedQty": {"bsonType": NUMBER_TYPES, "minimum": 0},
                    },
                },
            },
        },
    },
    "salesOrders": {
        "bsonType": "object",
        "required": ["salesOrderId", "warehouseId", "items", "status", "orderDate"],
        "properties": {
            "salesOrderId": {"bsonType": "string", "minLength": 1},
            "warehouseId": {"bsonType": "string", "minLength": 1},
            "status": {"enum": ["pending", "confirmed", "completed", "cancelled"]},
            "orderDate": {"bsonType": DATE_TYPES},
            "totalAmount": {"bsonType": NUMBER_TYPES, "minimum": 0},
            "stockDeducted": {"bsonType": "bool"},
            "stockRestored": {"bsonType": "bool"},
            "notes": {"bsonType": "string"},
            "items": {
                "bsonType": "array",
                "minItems": 1,
                "items": {
                    "bsonType": "object",
                    "required": ["productId", "qty"],
                    "properties": {
                        "productId": {"bsonType": "string", "minLength": 1},
                        "qty": {"bsonType": NUMBER_TYPES, "minimum": 1},
                        "unitPrice": {"bsonType": NUMBER_TYPES, "minimum": 0},
                        "lineTotal": {"bsonType": NUMBER_TYPES, "minimum": 0},
                    },
                },
            },
        },
    },
    "stockTransfers": {
        "bsonType": "object",
        "required": ["transferId", "fromWarehouseId", "toWarehouseId", "items", "status"],
        "properties": {
            "transferId": {"bsonType": "string", "minLength": 1},
            "fromWarehouseId": {"bsonType": "string", "minLength": 1},
            "toWarehouseId": {"bsonType": "string", "minLength": 1},
            "status": {"enum": ["pending", "completed", "cancelled"]},
            "transferDate": {"bsonType": DATE_TYPES},
            "notes": {"bsonType": "string"},
            "items": {
                "bsonType": "array",
                "minItems": 1,
                "items": {
                    "bsonType": "object",
                    "required": ["productId", "qty"],
                    "properties": {
                        "productId": {"bsonType": "string", "minLength": 1},
                        "qty": {"bsonType": NUMBER_TYPES, "minimum": 1},
                    },
                },
            },
        },
    },
    "stockMovements": {
        "bsonType": "object",
        "required": ["movementId", "warehouseId", "productId", "changeQty", "reason", "date"],
        "properties": {
            "movementId": {"bsonType": "string", "minLength": 1},
            "warehouseId": {"bsonType": "string", "minLength": 1},
            "productId": {"bsonType": "string", "minLength": 1},
            "changeQty": {"bsonType": NUMBER_TYPES},
            "reason": {
                "enum": [
                    "transfer-out",
                    "transfer-in",
                    "sale",
                    "sale-cancellation",
                    "purchase-receive",
                    "initial-stock",
                    "adjustment",
                ]
            },
            "referenceId": {"bsonType": "string"},
            "date": {"bsonType": DATE_TYPES},
        },
    },
}

INDEX_SPECS = {
    "products": [
        ([("sku", ASCENDING)], {"unique": True, "sparse": True}),
        ([("productId", ASCENDING)], {"unique": True}),
        ([("category", ASCENDING)], {}),
    ],
    "warehouses": [
        ([("warehouseId", ASCENDING)], {"unique": True}),
    ],
    "suppliers": [
        ([("supplierId", ASCENDING)], {"unique": True}),
    ],
    "warehouseStocks": [
        ([("warehouseId", ASCENDING), ("productId", ASCENDING)], {"unique": True}),
        ([("productId", ASCENDING)], {}),
    ],
    "purchaseOrders": [
        ([("purchaseOrderId", ASCENDING)], {"unique": True}),
        ([("orderDate", ASCENDING)], {}),
        ([("warehouseId", ASCENDING), ("status", ASCENDING)], {}),
    ],
    "salesOrders": [
        ([("salesOrderId", ASCENDING)], {"unique": True}),
        ([("orderDate", ASCENDING)], {}),
        ([("warehouseId", ASCENDING), ("status", ASCENDING)], {}),
    ],
    "stockTransfers": [
        ([("transferId", ASCENDING)], {"unique": True}),
        ([("transferDate", DESCENDING)], {}),
    ],
    "stockMovements": [
        ([("movementId", ASCENDING)], {"unique": True, "sparse": True}),
        ([("productId", ASCENDING), ("date", DESCENDING)], {}),
        ([("warehouseId", ASCENDING), ("date", DESCENDING)], {}),
        ([("referenceId", ASCENDING)], {}),
    ],
}


def serialize(doc):
    if isinstance(doc, list):
        return [serialize(x) for x in doc]
    if isinstance(doc, dict):
        return {("id" if k == "_id" else k): serialize(v) for k, v in doc.items()}
    if isinstance(doc, ObjectId):
        return str(doc)
    if isinstance(doc, datetime):
        if doc.tzinfo is None:
            doc = doc.replace(tzinfo=timezone.utc)
        return doc.isoformat()
    return doc


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_datetime(value) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str) and value.strip():
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return utc_now()


def _has_duplicates(collection, keys: list[tuple[str, int]], sparse: bool = False) -> list:
    fields = [k for k, _ in keys]
    match_stage = {}
    if sparse:
        match_stage = {f: {"$exists": True, "$ne": None} for f in fields}
    group_id = {f: f"${f}" for f in fields}
    pipeline = []
    if match_stage:
        pipeline.append({"$match": match_stage})
    pipeline.extend([
        {"$group": {"_id": group_id, "count": {"$sum": 1}}},
        {"$match": {"count": {"$gt": 1}}},
        {"$limit": 5},
    ])
    return list(collection.aggregate(pipeline))


def init_database(target_db=None) -> dict:
    """Idempotently create all 8 collections, apply $jsonSchema validators, and create indexes."""
    active_db = target_db if target_db is not None else db
    existing = set(active_db.list_collection_names())
    report = {"collections": [], "validatorsApplied": [], "indexesCreated": [], "warnings": []}

    for name in COLLECTIONS:
        schema = COLLECTION_SCHEMAS[name]
        if name not in existing:
            try:
                active_db.create_collection(
                    name,
                    validator={"$jsonSchema": schema},
                    validationLevel="moderate",
                    validationAction="error",
                )
                report["collections"].append(name)
                report["validatorsApplied"].append(name)
            except CollectionInvalid:
                pass
        else:
            try:
                active_db.command(
                    {
                        "collMod": name,
                        "validator": {"$jsonSchema": schema},
                        "validationLevel": "moderate",
                        "validationAction": "error",
                    }
                )
                report["validatorsApplied"].append(name)
            except OperationFailure as exc:
                report["warnings"].append(f"collMod failed for {name}: {exc}")

    for name, specs in INDEX_SPECS.items():
        col = active_db[name]
        for keys, kwargs in specs:
            if kwargs.get("unique"):
                dups = _has_duplicates(col, keys, sparse=bool(kwargs.get("sparse")))
                if dups:
                    report["warnings"].append(
                        f"Skipped unique index {keys} on {name}: existing duplicate values detected ({dups})"
                    )
                    continue
            idx_name = col.create_index(keys, **kwargs)
            report["indexesCreated"].append(f"{name}.{idx_name}")

    return report


def init_indexes(target_db=None):
    return init_database(target_db=target_db)
