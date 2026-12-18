import uuid
from bson import ObjectId
from fastapi import HTTPException
from pymongo import ReadPreference
from pymongo.errors import DuplicateKeyError, PyMongoError
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

from ..db import client as default_client, db as default_db, parse_datetime, serialize, utc_now
from ..schemas import (
    PurchaseOrderCreate,
    PurchaseReceivePayload,
    SalesOrderCreate,
    SalesOrderStatusUpdate,
    TransferPayload,
)

SALES_TRANSITIONS = {
    "pending": {"confirmed", "completed", "cancelled"},
    "confirmed": {"completed", "cancelled"},
    "completed": {"cancelled"},
    "cancelled": set(),
}


def _gen_id(prefix: str) -> str:
    ts = utc_now().strftime("%y%m%d%H%M%S")
    suffix = uuid.uuid4().hex[:4].upper()
    return f"{prefix}-{ts}-{suffix}"


def _tx_options() -> dict:
    return {
        "read_concern": ReadConcern("snapshot"),
        "write_concern": WriteConcern("majority"),
        "read_preference": ReadPreference.PRIMARY,
    }


def _find_by_id_or_business_key(collection, identifier: str, key_field: str, session=None):
    doc = collection.find_one({key_field: identifier}, session=session)
    if doc:
        return doc
    if ObjectId.is_valid(identifier):
        return collection.find_one({"_id": ObjectId(identifier)}, session=session)
    return None


def _consolidate_items(items, extra_key=None):
    merged = {}
    for item in items:
        pid = item.productId
        if pid not in merged:
            entry = {"productId": pid, "qty": int(item.qty)}
            if extra_key:
                entry[extra_key] = getattr(item, extra_key)
            merged[pid] = entry
        else:
            merged[pid]["qty"] += int(item.qty)
    return list(merged.values())


# ---------------------------------------------------------------------------
# Phase 4: Sales Orders (Transactional Stock Deduction & Cancellation Restore)
# ---------------------------------------------------------------------------

def create_sales_order(payload: SalesOrderCreate, active_db=None, active_client=None) -> dict:
    adb = active_db if active_db is not None else default_db
    aclient = active_client if active_client is not None else default_client

    warehouse = adb.warehouses.find_one({"warehouseId": payload.warehouseId})
    if not warehouse:
        raise HTTPException(404, f"Warehouse '{payload.warehouseId}' not found")

    consolidated = _consolidate_items(payload.items)
    products_map = {}
    for entry in consolidated:
        prod = adb.products.find_one({"productId": entry["productId"]})
        if not prod:
            raise HTTPException(404, f"Product '{entry['productId']}' not found")
        products_map[entry["productId"]] = prod

    order_id = payload.salesOrderId.strip() if payload.salesOrderId and payload.salesOrderId.strip() else _gen_id("SO")
    now = utc_now()
    order_dt = parse_datetime(payload.orderDate) if payload.orderDate else now

    try:
        with aclient.start_session() as session:
            with session.start_transaction(**_tx_options()):
                enriched_items = []
                total_amount = 0.0
                movements = []

                for entry in consolidated:
                    pid = entry["productId"]
                    qty = entry["qty"]
                    prod = products_map[pid]
                    unit_price = float(prod.get("unitPrice", 0) or 0)
                    line_total = round(unit_price * qty, 2)

                    stock = adb.warehouseStocks.find_one(
                        {"warehouseId": payload.warehouseId, "productId": pid},
                        session=session,
                    )
                    available = int(stock.get("quantity", 0)) - int(stock.get("reservedQty", 0)) if stock else 0
                    if not stock or available < qty:
                        raise HTTPException(
                            400,
                            f"Insufficient available stock for product '{pid}' in warehouse '{payload.warehouseId}' (available: {available}, requested: {qty})",
                        )

                    adb.warehouseStocks.update_one(
                        {"_id": stock["_id"]},
                        {"$inc": {"quantity": -qty}, "$set": {"updatedAt": now}},
                        session=session,
                    )

                    enriched_items.append(
                        {
                            "productId": pid,
                            "productName": prod.get("name", pid),
                            "qty": qty,
                            "unitPrice": unit_price,
                            "lineTotal": line_total,
                        }
                    )
                    total_amount = round(total_amount + line_total, 2)
                    movements.append(
                        {
                            "movementId": f"{order_id}-SALE-{pid}-{uuid.uuid4().hex[:4].upper()}",
                            "warehouseId": payload.warehouseId,
                            "productId": pid,
                            "changeQty": -qty,
                            "reason": "sale",
                            "referenceId": order_id,
                            "date": now,
                        }
                    )

                order_doc = {
                    "salesOrderId": order_id,
                    "warehouseId": payload.warehouseId,
                    "items": enriched_items,
                    "totalAmount": total_amount,
                    "status": payload.status,
                    "stockDeducted": True,
                    "stockRestored": False,
                    "orderDate": order_dt,
                    "notes": payload.notes,
                    "createdAt": now,
                    "updatedAt": now,
                }
                res = adb.salesOrders.insert_one(order_doc, session=session)
                adb.stockMovements.insert_many(movements, session=session)
                created = adb.salesOrders.find_one({"_id": res.inserted_id}, session=session)
        return serialize(created)
    except HTTPException:
        raise
    except DuplicateKeyError:
        raise HTTPException(409, f"Sales order '{order_id}' already exists")
    except PyMongoError as exc:
        raise HTTPException(500, f"Sales order transaction failed and rolled back: {exc}")


def update_sales_order_status(
    identifier: str, payload: SalesOrderStatusUpdate, active_db=None, active_client=None
) -> dict:
    adb = active_db if active_db is not None else default_db
    aclient = active_client if active_client is not None else default_client

    now = utc_now()
    try:
        with aclient.start_session() as session:
            with session.start_transaction(**_tx_options()):
                order = _find_by_id_or_business_key(adb.salesOrders, identifier, "salesOrderId", session=session)
                if not order:
                    raise HTTPException(404, f"Sales order '{identifier}' not found")

                current_status = order.get("status", "pending")
                new_status = payload.status
                if new_status == current_status:
                    return serialize(order)
                if new_status not in SALES_TRANSITIONS.get(current_status, set()):
                    raise HTTPException(
                        400,
                        f"Invalid status transition from '{current_status}' to '{new_status}'",
                    )

                update_fields = {"status": new_status, "updatedAt": now}
                if new_status == "cancelled" and order.get("stockDeducted") and not order.get("stockRestored"):
                    movements = []
                    for item in order.get("items", []):
                        pid = item["productId"]
                        qty = int(item["qty"])
                        existing_stock = adb.warehouseStocks.find_one(
                            {"warehouseId": order["warehouseId"], "productId": pid},
                            session=session,
                        )
                        if existing_stock:
                            adb.warehouseStocks.update_one(
                                {"_id": existing_stock["_id"]},
                                {"$inc": {"quantity": qty}, "$set": {"updatedAt": now}},
                                session=session,
                            )
                        else:
                            adb.warehouseStocks.insert_one(
                                {
                                    "warehouseId": order["warehouseId"],
                                    "productId": pid,
                                    "quantity": qty,
                                    "reservedQty": 0,
                                    "createdAt": now,
                                    "updatedAt": now,
                                },
                                session=session,
                            )
                        movements.append(
                            {
                                "movementId": f"{order['salesOrderId']}-CANCEL-{pid}-{uuid.uuid4().hex[:4].upper()}",
                                "warehouseId": order["warehouseId"],
                                "productId": pid,
                                "changeQty": qty,
                                "reason": "sale-cancellation",
                                "referenceId": order["salesOrderId"],
                                "date": now,
                            }
                        )
                    if movements:
                        adb.stockMovements.insert_many(movements, session=session)
                    update_fields["stockRestored"] = True

                adb.salesOrders.update_one({"_id": order["_id"]}, {"$set": update_fields}, session=session)
                updated = adb.salesOrders.find_one({"_id": order["_id"]}, session=session)
        return serialize(updated)
    except HTTPException:
        raise
    except PyMongoError as exc:
        raise HTTPException(500, f"Sales order status update failed and rolled back: {exc}")


# ---------------------------------------------------------------------------
# Phase 5: Purchase Orders & Transactional Receiving (Partial & Full)
# ---------------------------------------------------------------------------

def create_purchase_order(payload: PurchaseOrderCreate, active_db=None) -> dict:
    adb = active_db if active_db is not None else default_db

    if not adb.suppliers.find_one({"supplierId": payload.supplierId}):
        raise HTTPException(404, f"Supplier '{payload.supplierId}' not found")
    if not adb.warehouses.find_one({"warehouseId": payload.warehouseId}):
        raise HTTPException(404, f"Warehouse '{payload.warehouseId}' not found")

    consolidated = _consolidate_items(payload.items, extra_key="unitCost")
    items = []
    total_cost = 0.0
    for entry in consolidated:
        prod = adb.products.find_one({"productId": entry["productId"]})
        if not prod:
            raise HTTPException(404, f"Product '{entry['productId']}' not found")
        unit_cost = float(entry.get("unitCost", 0) or 0)
        qty = int(entry["qty"])
        total_cost = round(total_cost + unit_cost * qty, 2)
        items.append(
            {
                "productId": entry["productId"],
                "productName": prod.get("name", entry["productId"]),
                "qty": qty,
                "unitCost": unit_cost,
                "receivedQty": 0,
            }
        )

    po_id = payload.purchaseOrderId.strip() if payload.purchaseOrderId and payload.purchaseOrderId.strip() else _gen_id("PO")
    now = utc_now()
    order_dt = parse_datetime(payload.orderDate) if payload.orderDate else now
    expected_dt = parse_datetime(payload.expectedDeliveryDate) if payload.expectedDeliveryDate else None

    doc = {
        "purchaseOrderId": po_id,
        "supplierId": payload.supplierId,
        "warehouseId": payload.warehouseId,
        "items": items,
        "totalCost": total_cost,
        "status": payload.status,
        "orderDate": order_dt,
        "expectedDeliveryDate": expected_dt,
        "receivedDate": None,
        "notes": payload.notes,
        "createdAt": now,
        "updatedAt": now,
    }
    try:
        res = adb.purchaseOrders.insert_one(doc)
        return serialize(adb.purchaseOrders.find_one({"_id": res.inserted_id}))
    except DuplicateKeyError:
        raise HTTPException(409, f"Purchase order '{po_id}' already exists")


def receive_purchase_order(
    identifier: str, payload: PurchaseReceivePayload, active_db=None, active_client=None
) -> dict:
    adb = active_db if active_db is not None else default_db
    aclient = active_client if active_client is not None else default_client

    now = utc_now()
    try:
        with aclient.start_session() as session:
            with session.start_transaction(**_tx_options()):
                po = _find_by_id_or_business_key(adb.purchaseOrders, identifier, "purchaseOrderId", session=session)
                if not po:
                    raise HTTPException(404, f"Purchase order '{identifier}' not found")
                if po.get("status") == "received":
                    raise HTTPException(400, f"Purchase order '{po['purchaseOrderId']}' has already been fully received")
                if po.get("status") == "cancelled":
                    raise HTTPException(400, f"Cancelled purchase order '{po['purchaseOrderId']}' cannot be received")

                if not adb.warehouses.find_one({"warehouseId": po["warehouseId"]}, session=session):
                    raise HTTPException(404, f"Receiving warehouse '{po['warehouseId']}' not found")

                po_items = [dict(it) for it in po.get("items", [])]
                item_by_pid = {it["productId"]: it for it in po_items}

                if payload.items:
                    to_receive = _consolidate_items(payload.items)
                else:
                    to_receive = []
                    for it in po_items:
                        remaining = int(it["qty"]) - int(it.get("receivedQty", 0))
                        if remaining > 0:
                            to_receive.append({"productId": it["productId"], "qty": remaining})

                if not to_receive:
                    raise HTTPException(400, "No remaining quantities to receive")

                movements = []
                for rec in to_receive:
                    pid = rec["productId"]
                    qty = int(rec["qty"])
                    if pid not in item_by_pid:
                        raise HTTPException(400, f"Product '{pid}' is not part of purchase order '{po['purchaseOrderId']}'")
                    if not adb.products.find_one({"productId": pid}, session=session):
                        raise HTTPException(404, f"Product '{pid}' not found")

                    po_item = item_by_pid[pid]
                    already_received = int(po_item.get("receivedQty", 0))
                    ordered = int(po_item["qty"])
                    remaining = ordered - already_received
                    if qty > remaining:
                        raise HTTPException(
                            400,
                            f"Cannot receive {qty} of '{pid}': only {remaining} outstanding (ordered {ordered}, received {already_received})",
                        )

                    po_item["receivedQty"] = already_received + qty

                    existing_stock = adb.warehouseStocks.find_one(
                        {"warehouseId": po["warehouseId"], "productId": pid},
                        session=session,
                    )
                    if existing_stock:
                        adb.warehouseStocks.update_one(
                            {"_id": existing_stock["_id"]},
                            {"$inc": {"quantity": qty}, "$set": {"updatedAt": now}},
                            session=session,
                        )
                    else:
                        adb.warehouseStocks.insert_one(
                            {
                                "warehouseId": po["warehouseId"],
                                "productId": pid,
                                "quantity": qty,
                                "reservedQty": 0,
                                "createdAt": now,
                                "updatedAt": now,
                            },
                            session=session,
                        )

                    movements.append(
                        {
                            "movementId": f"{po['purchaseOrderId']}-RCV-{pid}-{uuid.uuid4().hex[:4].upper()}",
                            "warehouseId": po["warehouseId"],
                            "productId": pid,
                            "changeQty": qty,
                            "reason": "purchase-receive",
                            "referenceId": po["purchaseOrderId"],
                            "date": now,
                        }
                    )

                all_received = all(int(it.get("receivedQty", 0)) >= int(it["qty"]) for it in po_items)
                new_status = "received" if all_received else "partially_received"
                update_doc = {
                    "items": po_items,
                    "status": new_status,
                    "updatedAt": now,
                }
                if all_received:
                    update_doc["receivedDate"] = now
                if payload.notes:
                    update_doc["notes"] = payload.notes

                adb.purchaseOrders.update_one({"_id": po["_id"]}, {"$set": update_doc}, session=session)
                adb.stockMovements.insert_many(movements, session=session)
                updated = adb.purchaseOrders.find_one({"_id": po["_id"]}, session=session)
        return serialize(updated)
    except HTTPException:
        raise
    except PyMongoError as exc:
        raise HTTPException(500, f"Purchase receiving transaction failed and rolled back: {exc}")


def cancel_purchase_order(identifier: str, active_db=None) -> dict:
    adb = active_db if active_db is not None else default_db
    po = _find_by_id_or_business_key(adb.purchaseOrders, identifier, "purchaseOrderId")
    if not po:
        raise HTTPException(404, f"Purchase order '{identifier}' not found")
    if po.get("status") in {"received", "partially_received"} or any(
        int(it.get("receivedQty", 0)) > 0 for it in po.get("items", [])
    ):
        raise HTTPException(400, "Cannot cancel a purchase order that has already received stock")
    if po.get("status") == "cancelled":
        return serialize(po)
    adb.purchaseOrders.update_one(
        {"_id": po["_id"]}, {"$set": {"status": "cancelled", "updatedAt": utc_now()}}
    )
    return serialize(adb.purchaseOrders.find_one({"_id": po["_id"]}))


# ---------------------------------------------------------------------------
# Phase 6: Transactional Stock Transfers (ACID Multi-Document Transaction)
# ---------------------------------------------------------------------------

def execute_transfer(
    payload: TransferPayload,
    active_db=None,
    active_client=None,
    simulate_failure: bool = False,
) -> dict:
    adb = active_db if active_db is not None else default_db
    aclient = active_client if active_client is not None else default_client

    if payload.fromWarehouseId == payload.toWarehouseId:
        raise HTTPException(400, "Source and destination warehouses must differ")

    if not adb.warehouses.find_one({"warehouseId": payload.fromWarehouseId}):
        raise HTTPException(404, f"Source warehouse '{payload.fromWarehouseId}' not found")
    if not adb.warehouses.find_one({"warehouseId": payload.toWarehouseId}):
        raise HTTPException(404, f"Destination warehouse '{payload.toWarehouseId}' not found")

    consolidated = _consolidate_items(payload.items)
    for entry in consolidated:
        if not adb.products.find_one({"productId": entry["productId"]}):
            raise HTTPException(404, f"Product '{entry['productId']}' not found")

    transfer_id = _gen_id("TR")
    now = utc_now()
    snapshots = []

    try:
        with aclient.start_session() as session:
            with session.start_transaction(**_tx_options()):
                for entry in consolidated:
                    pid = entry["productId"]
                    qty = entry["qty"]

                    src = adb.warehouseStocks.find_one(
                        {"warehouseId": payload.fromWarehouseId, "productId": pid},
                        session=session,
                    )
                    src_before = int(src.get("quantity", 0)) if src else 0
                    src_reserved = int(src.get("reservedQty", 0)) if src else 0
                    available = src_before - src_reserved
                    if not src or available < qty:
                        raise HTTPException(
                            400,
                            f"Insufficient available stock for '{pid}' in '{payload.fromWarehouseId}' (available: {available}, requested: {qty})",
                        )

                    dst = adb.warehouseStocks.find_one(
                        {"warehouseId": payload.toWarehouseId, "productId": pid},
                        session=session,
                    )
                    dst_before = int(dst.get("quantity", 0)) if dst else 0

                    adb.warehouseStocks.update_one(
                        {"_id": src["_id"]},
                        {"$inc": {"quantity": -qty}, "$set": {"updatedAt": now}},
                        session=session,
                    )

                    if simulate_failure:
                        raise RuntimeError(
                            "Simulated mid-transaction failure after source stock deduction to verify ACID rollback"
                        )

                    if dst:
                        adb.warehouseStocks.update_one(
                            {"_id": dst["_id"]},
                            {"$inc": {"quantity": qty}, "$set": {"updatedAt": now}},
                            session=session,
                        )
                    else:
                        adb.warehouseStocks.insert_one(
                            {
                                "warehouseId": payload.toWarehouseId,
                                "productId": pid,
                                "quantity": qty,
                                "reservedQty": 0,
                                "createdAt": now,
                                "updatedAt": now,
                            },
                            session=session,
                        )

                    adb.stockMovements.insert_many(
                        [
                            {
                                "movementId": f"{transfer_id}-OUT-{pid}",
                                "warehouseId": payload.fromWarehouseId,
                                "productId": pid,
                                "changeQty": -qty,
                                "reason": "transfer-out",
                                "referenceId": transfer_id,
                                "date": now,
                            },
                            {
                                "movementId": f"{transfer_id}-IN-{pid}",
                                "warehouseId": payload.toWarehouseId,
                                "productId": pid,
                                "changeQty": qty,
                                "reason": "transfer-in",
                                "referenceId": transfer_id,
                                "date": now,
                            },
                        ],
                        session=session,
                    )

                    snapshots.append(
                        {
                            "productId": pid,
                            "qty": qty,
                            "sourceBefore": src_before,
                            "sourceAfter": src_before - qty,
                            "destinationBefore": dst_before,
                            "destinationAfter": dst_before + qty,
                        }
                    )

                adb.stockTransfers.insert_one(
                    {
                        "transferId": transfer_id,
                        "fromWarehouseId": payload.fromWarehouseId,
                        "toWarehouseId": payload.toWarehouseId,
                        "items": consolidated,
                        "status": "completed",
                        "transferDate": now,
                        "notes": payload.notes,
                        "createdAt": now,
                    },
                    session=session,
                )

        return {
            "transferId": transfer_id,
            "status": "completed",
            "fromWarehouseId": payload.fromWarehouseId,
            "toWarehouseId": payload.toWarehouseId,
            "items": consolidated,
            "transferDate": now.isoformat(),
            "stockSnapshots": snapshots,
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            500,
            f"Transfer failed; transaction rolled back. Verify Mongo replica set: {exc}",
        )
