from datetime import timedelta
from pymongo import ReadPreference
from pymongo.errors import OperationFailure, PyMongoError, WriteError
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

from ..db import (
    COLLECTION_SCHEMAS,
    COLLECTIONS,
    client as default_client,
    db as default_db,
    init_database,
    serialize,
    utc_now,
)
from ..schemas import TransactionDemoPayload, TransferItem, TransferPayload
from .analytics import (
    get_inventory_report,
    get_low_stock_report,
    get_monthly_sales_trends,
    get_stock_by_warehouse,
)
from .inventory import execute_transfer


def _extract_winning_stage(plan: dict) -> tuple[str, str | None]:
    stage = plan.get("stage", "UNKNOWN")
    index_name = plan.get("indexName")
    if stage in ("IXSCAN", "COLLSCAN", "IDHACK"):
        return stage, index_name
    for key in ("inputStage", "queryPlan"):
        child = plan.get(key)
        if isinstance(child, dict):
            sub_stage, sub_idx = _extract_winning_stage(child)
            if sub_stage != "UNKNOWN":
                return sub_stage, sub_idx or index_name
    for child in plan.get("inputStages", []) or []:
        if isinstance(child, dict):
            sub_stage, sub_idx = _extract_winning_stage(child)
            if sub_stage != "UNKNOWN":
                return sub_stage, sub_idx or index_name
    return stage, index_name


def _summarize_explain(raw: dict) -> dict:
    exec_stats = raw.get("executionStats", {})
    qp = raw.get("queryPlanner", {})
    winning = qp.get("winningPlan", {})
    leaf_stage, index_name = _extract_winning_stage(winning)
    return {
        "executionTimeMillis": exec_stats.get("executionTimeMillis", 0),
        "totalDocsExamined": exec_stats.get("totalDocsExamined", 0),
        "totalKeysExamined": exec_stats.get("totalKeysExamined", 0),
        "nReturned": exec_stats.get("nReturned", 0),
        "topStage": winning.get("stage", "UNKNOWN"),
        "scanStage": leaf_stage,
        "indexUsed": index_name,
    }


def get_collections_overview(active_db=None, active_client=None) -> dict:
    adb = active_db if active_db is not None else default_db
    aclient = active_client if active_client is not None else default_client

    col_meta = {c["name"]: c for c in adb.list_collections()}
    overview = []
    for name in COLLECTIONS:
        col = adb[name]
        doc_count = col.count_documents({})
        idx_info = col.index_information()
        indexes = [
            {
                "name": idx_name,
                "key": spec.get("key", []),
                "unique": bool(spec.get("unique", False)),
                "sparse": bool(spec.get("sparse", False)),
            }
            for idx_name, spec in idx_info.items()
        ]
        options = col_meta.get(name, {}).get("options", {})
        validator = options.get("validator", {})
        has_validator = "$jsonSchema" in validator
        required_fields = validator.get("$jsonSchema", {}).get("required", []) if has_validator else []
        overview.append(
            {
                "name": name,
                "documentCount": doc_count,
                "indexCount": len(indexes),
                "indexes": indexes,
                "validationEnabled": has_validator,
                "validationLevel": options.get("validationLevel", "off"),
                "validationAction": options.get("validationAction", "none"),
                "requiredFields": required_fields,
            }
        )

    hello = aclient.admin.command("hello")
    replica_info = {
        "setName": hello.get("setName"),
        "isWritablePrimary": bool(hello.get("isWritablePrimary", False)),
        "hosts": hello.get("hosts", []),
        "transactionsSupported": bool(hello.get("setName")) and bool(hello.get("isWritablePrimary")),
    }
    try:
        rs = aclient.admin.command("replSetGetStatus")
        replica_info["members"] = [
            {"name": m.get("name"), "stateStr": m.get("stateStr"), "health": m.get("health")}
            for m in rs.get("members", [])
        ]
    except Exception:
        replica_info["members"] = []

    return {
        "databaseName": adb.name,
        "collections": overview,
        "replicaSet": replica_info,
    }


def get_aggregation_demos(active_db=None) -> dict:
    adb = active_db if active_db is not None else default_db
    by_wh = get_stock_by_warehouse(active_db=adb)
    inv = get_inventory_report(active_db=adb)
    low = get_low_stock_report(active_db=adb)
    monthly = get_monthly_sales_trends(active_db=adb)

    return {
        "demos": [
            {
                "id": "group-warehouse",
                "title": "Total Stock & Valuation by Warehouse",
                "operators": ["$lookup", "$unwind", "$addFields", "$group", "$sum", "$multiply", "$sort"],
                "purpose": "Joins warehouseStocks with products and warehouses, then groups by warehouseId to compute unit counts and inventory value.",
                "resultCount": len(by_wh["rows"]),
                "results": by_wh["rows"][:8],
            },
            {
                "id": "lookup-inventory",
                "title": "Enriched Inventory Projection ($lookup)",
                "operators": ["$lookup", "$unwind", "$addFields", "$subtract", "$multiply", "$project"],
                "purpose": "Combines warehouseStocks, products, and warehouses into a single projection with calculated available stock and valuation.",
                "resultCount": inv["totalItems"],
                "results": inv["rows"][:8],
            },
            {
                "id": "facet-low-stock",
                "title": "Low-Stock Detection with Exact Count ($facet + $expr)",
                "operators": ["$lookup", "$addFields", "$match", "$expr", "$lte", "$cond", "$facet"],
                "purpose": "Uses $expr to compare calculated available stock against product reorderLevel and $facet to return exact count and sorted rows in one query.",
                "resultCount": low["totalLowStock"],
                "results": low["rows"][:8],
            },
            {
                "id": "datetrunc-monthly-sales",
                "title": "Monthly Sales Trends ($dateTrunc + $group)",
                "operators": ["$match", "$convert", "$dateTrunc", "$group", "$sum", "$avg", "$sort"],
                "purpose": "Buckets completed/confirmed sales orders into calendar months using MongoDB $dateTrunc to calculate order volume, units sold, and revenue.",
                "resultCount": len(monthly["rows"]),
                "results": monthly["rows"][:12],
            },
        ]
    }


def run_index_performance_demo(active_db=None) -> dict:
    """Safely compares IXSCAN vs COLLSCAN using explain('executionStats') without altering any index."""
    adb = active_db if active_db is not None else default_db

    sample_stock = adb.warehouseStocks.find_one()
    sample_wh = sample_stock["warehouseId"] if sample_stock else "WH-LHR"
    sample_pid = sample_stock["productId"] if sample_stock else "PRD-101"

    stock_filter = {"warehouseId": sample_wh, "productId": sample_pid}
    indexed_stock = adb.command(
        {
            "explain": {
                "find": "warehouseStocks",
                "filter": stock_filter,
            },
            "verbosity": "executionStats",
        }
    )
    collscan_stock = adb.command(
        {
            "explain": {
                "find": "warehouseStocks",
                "filter": stock_filter,
                "hint": {"$natural": 1},
            },
            "verbosity": "executionStats",
        }
    )

    sample_mv = adb.stockMovements.find_one()
    mv_pid = sample_mv["productId"] if sample_mv else sample_pid
    mv_filter = {"productId": mv_pid}
    indexed_mv = adb.command(
        {
            "explain": {
                "find": "stockMovements",
                "filter": mv_filter,
                "sort": {"date": -1},
            },
            "verbosity": "executionStats",
        }
    )
    collscan_mv = adb.command(
        {
            "explain": {
                "find": "stockMovements",
                "filter": mv_filter,
                "sort": {"date": -1},
                "hint": {"$natural": 1},
            },
            "verbosity": "executionStats",
        }
    )

    total_stock_docs = adb.warehouseStocks.count_documents({})
    total_mv_docs = adb.stockMovements.count_documents({})

    return {
        "note": (
            "On small datasets, executionTimeMillis may read 0ms for both plans. "
            "Focus on scanStage (IXSCAN vs COLLSCAN) and totalDocsExamined vs nReturned to observe index selectivity."
        ),
        "benchmarks": [
            {
                "name": "Compound Unique Lookup on warehouseStocks",
                "collection": "warehouseStocks",
                "collectionDocs": total_stock_docs,
                "query": stock_filter,
                "indexed": _summarize_explain(indexed_stock),
                "nonIndexed": _summarize_explain(collscan_stock),
            },
            {
                "name": "Product Movement History Sorted by Date on stockMovements",
                "collection": "stockMovements",
                "collectionDocs": total_mv_docs,
                "query": {"filter": mv_filter, "sort": {"date": -1}},
                "indexed": _summarize_explain(indexed_mv),
                "nonIndexed": _summarize_explain(collscan_mv),
            },
        ],
    }


def run_validation_demo(active_db=None) -> dict:
    """Demonstrates real MongoDB $jsonSchema validation on an isolated demo collection without touching business data."""
    adb = active_db if active_db is not None else default_db
    demo_col_name = "_insights_validation_demo"
    schema = COLLECTION_SCHEMAS["warehouseStocks"]

    if demo_col_name not in adb.list_collection_names():
        adb.create_collection(
            demo_col_name,
            validator={"$jsonSchema": schema},
            validationLevel="strict",
            validationAction="error",
        )
    else:
        adb.command(
            {
                "collMod": demo_col_name,
                "validator": {"$jsonSchema": schema},
                "validationLevel": "strict",
                "validationAction": "error",
            }
        )

    col = adb[demo_col_name]
    valid_doc = {
        "warehouseId": "DEMO-WH",
        "productId": "DEMO-PRD",
        "quantity": 25,
        "reservedQty": 5,
        "createdAt": utc_now(),
    }
    res = col.insert_one(valid_doc)
    inserted_id = str(res.inserted_id)
    # Clean up the single valid demo document immediately
    col.delete_one({"_id": res.inserted_id})

    invalid_doc = {
        "warehouseId": "DEMO-WH",
        "quantity": -15,
        "reservedQty": -2,
    }
    rejection = {"rejected": False, "errorCode": None, "message": "", "details": None}
    try:
        bad_res = col.insert_one(dict(invalid_doc))
        col.delete_one({"_id": bad_res.inserted_id})
    except WriteError as exc:
        rejection = {
            "rejected": True,
            "errorCode": exc.code,
            "message": str(exc),
            "details": serialize(exc.details) if getattr(exc, "details", None) else None,
        }

    return serialize(
        {
            "collectionTested": demo_col_name,
            "schemaAppliedFrom": "warehouseStocks",
            "validTest": {
                "document": {k: v for k, v in valid_doc.items() if k != "_id"},
                "accepted": True,
                "insertedId": inserted_id,
                "cleanedUp": True,
            },
            "invalidTest": {
                "document": invalid_doc,
                **rejection,
            },
        }
    )


def run_transaction_demo(payload: TransactionDemoPayload, active_db=None, active_client=None) -> dict:
    """Runs a real MongoDB replica-set transaction (commit or rollback) safely."""
    adb = active_db if active_db is not None else default_db
    aclient = active_client if active_client is not None else default_client

    # If user supplied real warehouse/product IDs for rollback demo, verify rollback on real business collections
    if (
        payload.mode == "rollback"
        and payload.fromWarehouseId
        and payload.toWarehouseId
        and payload.productId
    ):
        src_before = adb.warehouseStocks.find_one(
            {"warehouseId": payload.fromWarehouseId, "productId": payload.productId}
        )
        dst_before = adb.warehouseStocks.find_one(
            {"warehouseId": payload.toWarehouseId, "productId": payload.productId}
        )
        transfers_before = adb.stockTransfers.count_documents({})
        movements_before = adb.stockMovements.count_documents({})

        error_msg = ""
        rolled_back = False
        try:
            execute_transfer(
                TransferPayload(
                    fromWarehouseId=payload.fromWarehouseId,
                    toWarehouseId=payload.toWarehouseId,
                    items=[TransferItem(productId=payload.productId, qty=payload.qty)],
                    notes="Simulated ACID rollback verification",
                ),
                active_db=adb,
                active_client=aclient,
                simulate_failure=True,
            )
        except Exception as exc:
            rolled_back = True
            error_msg = getattr(exc, "detail", str(exc))

        src_after = adb.warehouseStocks.find_one(
            {"warehouseId": payload.fromWarehouseId, "productId": payload.productId}
        )
        dst_after = adb.warehouseStocks.find_one(
            {"warehouseId": payload.toWarehouseId, "productId": payload.productId}
        )
        transfers_after = adb.stockTransfers.count_documents({})
        movements_after = adb.stockMovements.count_documents({})

        return {
            "mode": "rollback",
            "target": "warehouseStocks (real collections, zero data mutated)",
            "qty": payload.qty,
            "before": {
                "sourceWarehouse": payload.fromWarehouseId,
                "sourceQuantity": int(src_before["quantity"]) if src_before else 0,
                "destinationWarehouse": payload.toWarehouseId,
                "destinationQuantity": int(dst_before["quantity"]) if dst_before else 0,
                "transferCount": transfers_before,
                "movementCount": movements_before,
            },
            "after": {
                "sourceWarehouse": payload.fromWarehouseId,
                "sourceQuantity": int(src_after["quantity"]) if src_after else 0,
                "destinationWarehouse": payload.toWarehouseId,
                "destinationQuantity": int(dst_after["quantity"]) if dst_after else 0,
                "transferCount": transfers_after,
                "movementCount": movements_after,
            },
            "operationsAttempted": [
                f"Deduct {payload.qty} units from {payload.fromWarehouseId} ({payload.productId})",
                "Inject mid-transaction RuntimeError before destination credit",
                "MongoDB session aborts transaction and restores source stock",
            ],
            "committed": False,
            "rolledBack": rolled_back,
            "integrityVerified": (
                (src_before.get("quantity") if src_before else 0)
                == (src_after.get("quantity") if src_after else 0)
                and (dst_before.get("quantity") if dst_before else 0)
                == (dst_after.get("quantity") if dst_after else 0)
                and transfers_before == transfers_after
                and movements_before == movements_after
            ),
            "errorMessage": error_msg,
        }

    # Isolated safe transaction demonstration (works even on empty DB without altering business records)
    demo_col = adb["_insights_tx_demo"]
    demo_col.update_one(
        {"warehouseId": "DEMO-WH-SRC", "productId": "DEMO-ITEM"},
        {"$set": {"quantity": 100, "reservedQty": 0, "updatedAt": utc_now()}},
        upsert=True,
    )
    demo_col.update_one(
        {"warehouseId": "DEMO-WH-DST", "productId": "DEMO-ITEM"},
        {"$set": {"quantity": 20, "reservedQty": 0, "updatedAt": utc_now()}},
        upsert=True,
    )

    before_src = int(demo_col.find_one({"warehouseId": "DEMO-WH-SRC"})["quantity"])
    before_dst = int(demo_col.find_one({"warehouseId": "DEMO-WH-DST"})["quantity"])
    qty = min(payload.qty, 50)
    committed = False
    rolled_back = False
    error_msg = ""

    try:
        with aclient.start_session() as session:
            with session.start_transaction(
                read_concern=ReadConcern("snapshot"),
                write_concern=WriteConcern("majority"),
                read_preference=ReadPreference.PRIMARY,
            ):
                demo_col.update_one(
                    {"warehouseId": "DEMO-WH-SRC", "productId": "DEMO-ITEM"},
                    {"$inc": {"quantity": -qty}},
                    session=session,
                )
                if payload.mode == "rollback":
                    raise RuntimeError("Simulated mid-transaction failure after deducting source warehouse")
                demo_col.update_one(
                    {"warehouseId": "DEMO-WH-DST", "productId": "DEMO-ITEM"},
                    {"$inc": {"quantity": qty}},
                    session=session,
                )
        committed = True
    except (RuntimeError, PyMongoError) as exc:
        rolled_back = True
        error_msg = str(exc)

    after_src = int(demo_col.find_one({"warehouseId": "DEMO-WH-SRC"})["quantity"])
    after_dst = int(demo_col.find_one({"warehouseId": "DEMO-WH-DST"})["quantity"])

    return {
        "mode": payload.mode,
        "target": "_insights_tx_demo (isolated collection)",
        "qty": qty,
        "before": {
            "sourceWarehouse": "DEMO-WH-SRC",
            "sourceQuantity": before_src,
            "destinationWarehouse": "DEMO-WH-DST",
            "destinationQuantity": before_dst,
        },
        "after": {
            "sourceWarehouse": "DEMO-WH-SRC",
            "sourceQuantity": after_src,
            "destinationWarehouse": "DEMO-WH-DST",
            "destinationQuantity": after_dst,
        },
        "operationsAttempted": (
            [
                f"Start MongoDB replica-set transaction (snapshot read / majority write)",
                f"Deduct {qty} units from DEMO-WH-SRC",
                f"Credit {qty} units to DEMO-WH-DST",
                "Commit transaction atomically",
            ]
            if payload.mode == "commit"
            else [
                "Start MongoDB replica-set transaction (snapshot read / majority write)",
                f"Deduct {qty} units from DEMO-WH-SRC",
                "Trigger simulated failure before destination update",
                "Abort transaction and roll back source deduction",
            ]
        ),
        "committed": committed,
        "rolledBack": rolled_back,
        "integrityVerified": (
            (after_src == before_src - qty and after_dst == before_dst + qty)
            if payload.mode == "commit"
            else (after_src == before_src and after_dst == before_dst)
        ),
        "errorMessage": error_msg,
    }


def seed_demo_data(active_db=None) -> dict:
    """Idempotently inserts realistic demo records across all 8 collections without deleting existing user data."""
    adb = active_db if active_db is not None else default_db
    init_database(target_db=adb)
    now = utc_now()
    inserted = {c: 0 for c in COLLECTIONS}

    products = [
        {"productId": "PRD-101", "sku": "LAP-PRO-14", "name": "ProBook 14 Laptop", "category": "Electronics", "unitPrice": 1150.0, "reorderLevel": 10},
        {"productId": "PRD-102", "sku": "MON-4K-27", "name": "UltraView 27 4K Monitor", "category": "Electronics", "unitPrice": 420.0, "reorderLevel": 8},
        {"productId": "PRD-103", "sku": "KEY-MEC-01", "name": "Mechanical Keyboard", "category": "Accessories", "unitPrice": 95.0, "reorderLevel": 15},
        {"productId": "PRD-104", "sku": "CHR-ERG-09", "name": "Ergonomic Office Chair", "category": "Furniture", "unitPrice": 280.0, "reorderLevel": 6},
        {"productId": "PRD-105", "sku": "HUB-USB-C8", "name": "USB-C Multiport Hub", "category": "Accessories", "unitPrice": 45.0, "reorderLevel": 20},
    ]
    for p in products:
        if not adb.products.find_one({"productId": p["productId"]}):
            adb.products.insert_one({**p, "createdAt": now, "updatedAt": now})
            inserted["products"] += 1

    warehouses = [
        {"warehouseId": "WH-LHR", "name": "Lahore Central Hub", "city": "Lahore", "location": "Sundar Industrial Estate", "capacity": 5000},
        {"warehouseId": "WH-KHI", "name": "Karachi Port Depot", "city": "Karachi", "location": "Port Qasim Zone", "capacity": 8000},
        {"warehouseId": "WH-ISB", "name": "Islamabad North Warehouse", "city": "Islamabad", "location": "I-9 Industrial Area", "capacity": 3500},
    ]
    for w in warehouses:
        if not adb.warehouses.find_one({"warehouseId": w["warehouseId"]}):
            adb.warehouses.insert_one({**w, "createdAt": now, "updatedAt": now})
            inserted["warehouses"] += 1

    suppliers = [
        {"supplierId": "SUP-01", "name": "Apex Tech Distributors", "contact": "orders@apextech.example", "leadTimeDays": 3},
        {"supplierId": "SUP-02", "name": "Global Office Supply Co.", "contact": "supply@globaloffice.example", "leadTimeDays": 7},
        {"supplierId": "SUP-03", "name": "Rapid Logistics Hardware", "contact": "sales@rapidhw.example", "leadTimeDays": 5},
    ]
    for s in suppliers:
        if not adb.suppliers.find_one({"supplierId": s["supplierId"]}):
            adb.suppliers.insert_one({**s, "createdAt": now, "updatedAt": now})
            inserted["suppliers"] += 1

    # Carefully structured stock: includes surplus (WH-KHI PRD-101=65, WH-LHR PRD-103=90),
    # low-stock solvable by transfer (WH-ISB PRD-101=4), and low-stock needing purchase (WH-LHR PRD-105=6)
    stocks = [
        {"warehouseId": "WH-LHR", "productId": "PRD-101", "quantity": 18, "reservedQty": 2},
        {"warehouseId": "WH-KHI", "productId": "PRD-101", "quantity": 65, "reservedQty": 5},
        {"warehouseId": "WH-ISB", "productId": "PRD-101", "quantity": 6, "reservedQty": 2},
        {"warehouseId": "WH-LHR", "productId": "PRD-102", "quantity": 28, "reservedQty": 3},
        {"warehouseId": "WH-KHI", "productId": "PRD-102", "quantity": 5, "reservedQty": 1},
        {"warehouseId": "WH-LHR", "productId": "PRD-103", "quantity": 90, "reservedQty": 5},
        {"warehouseId": "WH-ISB", "productId": "PRD-103", "quantity": 10, "reservedQty": 2},
        {"warehouseId": "WH-KHI", "productId": "PRD-104", "quantity": 24, "reservedQty": 0},
        {"warehouseId": "WH-LHR", "productId": "PRD-105", "quantity": 10, "reservedQty": 4},
        {"warehouseId": "WH-KHI", "productId": "PRD-105", "quantity": 18, "reservedQty": 2},
    ]
    for st in stocks:
        if not adb.warehouseStocks.find_one({"warehouseId": st["warehouseId"], "productId": st["productId"]}):
            adb.warehouseStocks.insert_one({**st, "createdAt": now, "updatedAt": now})
            inserted["warehouseStocks"] += 1

    purchase_orders = [
        {
            "purchaseOrderId": "PO-DEMO-001",
            "supplierId": "SUP-01",
            "warehouseId": "WH-LHR",
            "status": "received",
            "orderDate": now - timedelta(days=40),
            "expectedDeliveryDate": now - timedelta(days=35),
            "receivedDate": now - timedelta(days=34),
            "totalCost": 18400.0,
            "items": [{"productId": "PRD-101", "productName": "ProBook 14 Laptop", "qty": 20, "unitCost": 920.0, "receivedQty": 20}],
            "notes": "Demo received replenishment",
        },
        {
            "purchaseOrderId": "PO-DEMO-002",
            "supplierId": "SUP-03",
            "warehouseId": "WH-LHR",
            "status": "ordered",
            "orderDate": now - timedelta(days=2),
            "expectedDeliveryDate": now + timedelta(days=3),
            "receivedDate": None,
            "totalCost": 1500.0,
            "items": [{"productId": "PRD-105", "productName": "USB-C Multiport Hub", "qty": 50, "unitCost": 30.0, "receivedQty": 0}],
            "notes": "Open demo PO ready to receive",
        },
    ]
    for po in purchase_orders:
        if not adb.purchaseOrders.find_one({"purchaseOrderId": po["purchaseOrderId"]}):
            adb.purchaseOrders.insert_one({**po, "createdAt": now, "updatedAt": now})
            inserted["purchaseOrders"] += 1

    sales_orders = [
        {
            "salesOrderId": "SO-DEMO-001",
            "warehouseId": "WH-LHR",
            "status": "completed",
            "orderDate": now - timedelta(days=62),
            "totalAmount": 12450.0,
            "stockDeducted": True,
            "stockRestored": False,
            "items": [
                {"productId": "PRD-101", "productName": "ProBook 14 Laptop", "qty": 10, "unitPrice": 1150.0, "lineTotal": 11500.0},
                {"productId": "PRD-103", "productName": "Mechanical Keyboard", "qty": 10, "unitPrice": 95.0, "lineTotal": 950.0},
            ],
            "notes": "Corporate Q4 batch",
        },
        {
            "salesOrderId": "SO-DEMO-002",
            "warehouseId": "WH-KHI",
            "status": "completed",
            "orderDate": now - timedelta(days=32),
            "totalAmount": 9890.0,
            "stockDeducted": True,
            "stockRestored": False,
            "items": [
                {"productId": "PRD-101", "productName": "ProBook 14 Laptop", "qty": 6, "unitPrice": 1150.0, "lineTotal": 6900.0},
                {"productId": "PRD-102", "productName": "UltraView 27 4K Monitor", "qty": 5, "unitPrice": 420.0, "lineTotal": 2100.0},
                {"productId": "PRD-105", "productName": "USB-C Multiport Hub", "qty": 20, "unitPrice": 45.0, "lineTotal": 900.0},
            ],
            "notes": "Regional distributor order",
        },
        {
            "salesOrderId": "SO-DEMO-003",
            "warehouseId": "WH-LHR",
            "status": "completed",
            "orderDate": now - timedelta(days=5),
            "totalAmount": 6165.0,
            "stockDeducted": True,
            "stockRestored": False,
            "items": [
                {"productId": "PRD-101", "productName": "ProBook 14 Laptop", "qty": 4, "unitPrice": 1150.0, "lineTotal": 4600.0},
                {"productId": "PRD-103", "productName": "Mechanical Keyboard", "qty": 15, "unitPrice": 95.0, "lineTotal": 1425.0},
                {"productId": "PRD-104", "productName": "Ergonomic Office Chair", "qty": 1, "unitPrice": 280.0, "lineTotal": 280.0},
            ],
            "notes": "Recent enterprise sale",
        },
    ]
    for so in sales_orders:
        if not adb.salesOrders.find_one({"salesOrderId": so["salesOrderId"]}):
            adb.salesOrders.insert_one({**so, "createdAt": now, "updatedAt": now})
            inserted["salesOrders"] += 1

    transfers = [
        {
            "transferId": "TR-DEMO-001",
            "fromWarehouseId": "WH-KHI",
            "toWarehouseId": "WH-LHR",
            "items": [{"productId": "PRD-101", "qty": 5}],
            "status": "completed",
            "transferDate": now - timedelta(days=10),
            "notes": "Demo inter-warehouse rebalancing",
        }
    ]
    for tr in transfers:
        if not adb.stockTransfers.find_one({"transferId": tr["transferId"]}):
            adb.stockTransfers.insert_one({**tr, "createdAt": now})
            inserted["stockTransfers"] += 1

    movements = [
        {"movementId": "MV-DEMO-001", "warehouseId": "WH-LHR", "productId": "PRD-101", "changeQty": 20, "reason": "purchase-receive", "referenceId": "PO-DEMO-001", "date": now - timedelta(days=34)},
        {"movementId": "MV-DEMO-002", "warehouseId": "WH-KHI", "productId": "PRD-101", "changeQty": -5, "reason": "transfer-out", "referenceId": "TR-DEMO-001", "date": now - timedelta(days=10)},
        {"movementId": "MV-DEMO-003", "warehouseId": "WH-LHR", "productId": "PRD-101", "changeQty": 5, "reason": "transfer-in", "referenceId": "TR-DEMO-001", "date": now - timedelta(days=10)},
        {"movementId": "MV-DEMO-004", "warehouseId": "WH-LHR", "productId": "PRD-101", "changeQty": -4, "reason": "sale", "referenceId": "SO-DEMO-003", "date": now - timedelta(days=5)},
        {"movementId": "MV-DEMO-005", "warehouseId": "WH-LHR", "productId": "PRD-103", "changeQty": -15, "reason": "sale", "referenceId": "SO-DEMO-003", "date": now - timedelta(days=5)},
    ]
    for mv in movements:
        if not adb.stockMovements.find_one({"movementId": mv["movementId"]}):
            adb.stockMovements.insert_one(mv)
            inserted["stockMovements"] += 1

    return {"ok": True, "inserted": inserted}
