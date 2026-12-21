import uuid
from bson import ObjectId
from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError

from ..db import db as default_db, parse_datetime, serialize, utc_now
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


def _find_by_id_or_business_key(collection, identifier: str, key_field: str):
    doc = collection.find_one({key_field: identifier})
    if doc:
        return doc
    if ObjectId.is_valid(identifier):
        return collection.find_one({"_id": ObjectId(identifier)})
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


def _atomic_deduct_stock(adb, warehouse_id: str, product_id: str, qty: int, now):
    """Atomically deducts stock only if (quantity - reservedQty) >= qty, preventing negative available stock."""
    return adb.warehouseStocks.find_one_and_update(
        {
            "warehouseId": warehouse_id,
            "productId": product_id,
            "$expr": {
                "$gte": [
                    {"$subtract": [{"$ifNull": ["$quantity", 0]}, {"$ifNull": ["$reservedQty", 0]}]},
                    qty,
                ]
            },
        },
        {"$inc": {"quantity": -qty}, "$set": {"updatedAt": now}},
        return_document=ReturnDocument.AFTER,
    )


def _compensate_stock_deltas(adb, adjustments: list[tuple[ObjectId, int]], now):
    """Reverses previously applied stock updates when a multi-step operation fails mid-way."""
    for stock_oid, delta in reversed(adjustments):
        try:
            adb.warehouseStocks.update_one(
                {"_id": stock_oid},
                {"$inc": {"quantity": delta}, "$set": {"updatedAt": now}},
            )
        except PyMongoError:
            pass


# ---------------------------------------------------------------------------
# Sales Orders (Atomic Single-Document Stock Guards + Failure Compensation)
# ---------------------------------------------------------------------------

def create_sales_order(
    payload: SalesOrderCreate,
    active_db=None,
    simulate_failure: bool = False,
) -> dict:
    adb = active_db if active_db is not None else default_db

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

    order_id = (
        payload.salesOrderId.strip()
        if payload.salesOrderId and payload.salesOrderId.strip()
        else _gen_id("SO")
    )
    if adb.salesOrders.find_one({"salesOrderId": order_id}):
        raise HTTPException(409, f"Sales order '{order_id}' already exists")

    # Pre-check availability across all items before deducting any stock
    for entry in consolidated:
        pid = entry["productId"]
        qty = entry["qty"]
        stock = adb.warehouseStocks.find_one(
            {"warehouseId": payload.warehouseId, "productId": pid}
        )
        available = (
            int(stock.get("quantity", 0)) - int(stock.get("reservedQty", 0))
            if stock
            else 0
        )
        if not stock or available < qty:
            raise HTTPException(
                400,
                f"Insufficient available stock for product '{pid}' in warehouse '{payload.warehouseId}' (available: {available}, requested: {qty})",
            )

    now = utc_now()
    order_dt = parse_datetime(payload.orderDate) if payload.orderDate else now

    deducted: list[tuple[ObjectId, int]] = []
    inserted_order_id = None
    enriched_items = []
    total_amount = 0.0
    movements = []

    try:
        for entry in consolidated:
            pid = entry["productId"]
            qty = entry["qty"]
            prod = products_map[pid]
            unit_price = float(prod.get("unitPrice", 0) or 0)
            line_total = round(unit_price * qty, 2)

            updated_stock = _atomic_deduct_stock(adb, payload.warehouseId, pid, qty, now)
            if not updated_stock:
                current = adb.warehouseStocks.find_one(
                    {"warehouseId": payload.warehouseId, "productId": pid}
                )
                avail_now = (
                    int(current.get("quantity", 0)) - int(current.get("reservedQty", 0))
                    if current
                    else 0
                )
                raise HTTPException(
                    400,
                    f"Insufficient available stock for product '{pid}' in warehouse '{payload.warehouseId}' (available: {avail_now}, requested: {qty})",
                )
            deducted.append((updated_stock["_id"], qty))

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

        if simulate_failure:
            raise RuntimeError("Simulated mid-operation failure after deducting stock")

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
        res = adb.salesOrders.insert_one(order_doc)
        inserted_order_id = res.inserted_id
        adb.stockMovements.insert_many(movements)
        created = adb.salesOrders.find_one({"_id": inserted_order_id})
        return serialize(created)
    except HTTPException:
        _compensate_stock_deltas(adb, deducted, utc_now())
        if inserted_order_id is not None:
            adb.salesOrders.delete_one({"_id": inserted_order_id})
        raise
    except DuplicateKeyError:
        _compensate_stock_deltas(adb, deducted, utc_now())
        if inserted_order_id is not None:
            adb.salesOrders.delete_one({"_id": inserted_order_id})
        raise HTTPException(409, f"Sales order '{order_id}' already exists")
    except Exception as exc:
        _compensate_stock_deltas(adb, deducted, utc_now())
        if inserted_order_id is not None:
            adb.salesOrders.delete_one({"_id": inserted_order_id})
            adb.stockMovements.delete_many({"referenceId": order_id})
        raise HTTPException(500, f"Sales order failed; deducted stock restored via compensation: {exc}")


def update_sales_order_status(
    identifier: str, payload: SalesOrderStatusUpdate, active_db=None
) -> dict:
    adb = active_db if active_db is not None else default_db

    order = _find_by_id_or_business_key(adb.salesOrders, identifier, "salesOrderId")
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

    now = utc_now()
    if new_status == "cancelled" and order.get("stockDeducted") and not order.get("stockRestored"):
        # Atomically claim the cancellation so stock can never be restored twice
        claimed = adb.salesOrders.find_one_and_update(
            {
                "_id": order["_id"],
                "status": current_status,
                "stockRestored": {"$ne": True},
            },
            {"$set": {"status": "cancelled", "stockRestored": True, "updatedAt": now}},
            return_document=ReturnDocument.AFTER,
        )
        if not claimed:
            raise HTTPException(409, "Sales order status changed concurrently; please retry")

        restored_deltas: list[tuple[ObjectId, int]] = []
        created_stock_ids: list[ObjectId] = []
        movements = []
        try:
            for item in order.get("items", []):
                pid = item["productId"]
                qty = int(item["qty"])
                existing_stock = adb.warehouseStocks.find_one(
                    {"warehouseId": order["warehouseId"], "productId": pid}
                )
                if existing_stock:
                    adb.warehouseStocks.update_one(
                        {"_id": existing_stock["_id"]},
                        {"$inc": {"quantity": qty}, "$set": {"updatedAt": now}},
                    )
                    restored_deltas.append((existing_stock["_id"], -qty))
                else:
                    ins = adb.warehouseStocks.insert_one(
                        {
                            "warehouseId": order["warehouseId"],
                            "productId": pid,
                            "quantity": qty,
                            "reservedQty": 0,
                            "createdAt": now,
                            "updatedAt": now,
                        }
                    )
                    created_stock_ids.append(ins.inserted_id)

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
                adb.stockMovements.insert_many(movements)
            return serialize(claimed)
        except Exception as exc:
            _compensate_stock_deltas(adb, restored_deltas, utc_now())
            for sid in created_stock_ids:
                adb.warehouseStocks.delete_one({"_id": sid})
            adb.salesOrders.update_one(
                {"_id": order["_id"]},
                {"$set": {"status": current_status, "stockRestored": False, "updatedAt": utc_now()}},
            )
            raise HTTPException(500, f"Sales cancellation failed and was compensated: {exc}")

    updated = adb.salesOrders.find_one_and_update(
        {"_id": order["_id"], "status": current_status},
        {"$set": {"status": new_status, "updatedAt": now}},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        raise HTTPException(409, "Sales order status changed concurrently; please retry")
    return serialize(updated)


# ---------------------------------------------------------------------------
# Purchase Orders & Receiving (Atomic Status Guard + Failure Compensation)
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

    po_id = (
        payload.purchaseOrderId.strip()
        if payload.purchaseOrderId and payload.purchaseOrderId.strip()
        else _gen_id("PO")
    )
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
    identifier: str,
    payload: PurchaseReceivePayload,
    active_db=None,
    simulate_failure: bool = False,
) -> dict:
    adb = active_db if active_db is not None else default_db

    po = _find_by_id_or_business_key(adb.purchaseOrders, identifier, "purchaseOrderId")
    if not po:
        raise HTTPException(404, f"Purchase order '{identifier}' not found")
    if po.get("status") == "received":
        raise HTTPException(400, f"Purchase order '{po['purchaseOrderId']}' has already been fully received")
    if po.get("status") == "cancelled":
        raise HTTPException(400, f"Cancelled purchase order '{po['purchaseOrderId']}' cannot be received")

    if not adb.warehouses.find_one({"warehouseId": po["warehouseId"]}):
        raise HTTPException(404, f"Receiving warehouse '{po['warehouseId']}' not found")

    original_items = [dict(it) for it in po.get("items", [])]
    original_status = po.get("status")
    original_received_date = po.get("receivedDate")
    original_updated_at = po.get("updatedAt")
    original_notes = po.get("notes", "")

    po_items = [dict(it) for it in original_items]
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

    # Validate all requested items before mutating any state
    for rec in to_receive:
        pid = rec["productId"]
        qty = int(rec["qty"])
        if pid not in item_by_pid:
            raise HTTPException(400, f"Product '{pid}' is not part of purchase order '{po['purchaseOrderId']}'")
        if not adb.products.find_one({"productId": pid}):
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

    now = utc_now()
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

    # Optimistic concurrency guard on PO document so duplicate concurrent receives cannot double-credit
    po_filter = {"_id": po["_id"], "status": original_status}
    if original_updated_at is not None:
        po_filter["updatedAt"] = original_updated_at
    claimed_po = adb.purchaseOrders.find_one_and_update(
        po_filter,
        {"$set": update_doc},
        return_document=ReturnDocument.AFTER,
    )
    if not claimed_po:
        raise HTTPException(409, "Purchase order was modified concurrently; please retry")

    credited_deltas: list[tuple[ObjectId, int]] = []
    created_stock_ids: list[ObjectId] = []
    movements = []

    try:
        for rec in to_receive:
            pid = rec["productId"]
            qty = int(rec["qty"])
            existing_stock = adb.warehouseStocks.find_one(
                {"warehouseId": po["warehouseId"], "productId": pid}
            )
            if existing_stock:
                adb.warehouseStocks.update_one(
                    {"_id": existing_stock["_id"]},
                    {"$inc": {"quantity": qty}, "$set": {"updatedAt": now}},
                )
                credited_deltas.append((existing_stock["_id"], -qty))
            else:
                ins = adb.warehouseStocks.insert_one(
                    {
                        "warehouseId": po["warehouseId"],
                        "productId": pid,
                        "quantity": qty,
                        "reservedQty": 0,
                        "createdAt": now,
                        "updatedAt": now,
                    }
                )
                created_stock_ids.append(ins.inserted_id)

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

        if simulate_failure:
            raise RuntimeError("Simulated mid-operation failure during purchase receiving")

        adb.stockMovements.insert_many(movements)
        return serialize(claimed_po)
    except Exception as exc:
        _compensate_stock_deltas(adb, credited_deltas, utc_now())
        for sid in created_stock_ids:
            adb.warehouseStocks.delete_one({"_id": sid})
        adb.purchaseOrders.update_one(
            {"_id": po["_id"]},
            {
                "$set": {
                    "items": original_items,
                    "status": original_status,
                    "receivedDate": original_received_date,
                    "notes": original_notes,
                    "updatedAt": original_updated_at or utc_now(),
                }
            },
        )
        raise HTTPException(500, f"Purchase receiving failed; changes reverted via compensation: {exc}")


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
# Stock Transfers (Atomic Source Guard + Compensating Recovery on Failure)
# ---------------------------------------------------------------------------

def execute_transfer(
    payload: TransferPayload,
    active_db=None,
    simulate_failure: bool = False,
) -> dict:
    adb = active_db if active_db is not None else default_db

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

    # Pre-check source availability for all items before applying any updates
    for entry in consolidated:
        pid = entry["productId"]
        qty = entry["qty"]
        src = adb.warehouseStocks.find_one(
            {"warehouseId": payload.fromWarehouseId, "productId": pid}
        )
        available = (
            int(src.get("quantity", 0)) - int(src.get("reservedQty", 0))
            if src
            else 0
        )
        if not src or available < qty:
            raise HTTPException(
                400,
                f"Insufficient available stock for '{pid}' in '{payload.fromWarehouseId}' (available: {available}, requested: {qty})",
            )

    transfer_id = _gen_id("TR")
    now = utc_now()
    snapshots = []
    source_debited: list[tuple[ObjectId, int]] = []
    dest_credited: list[tuple[ObjectId, int]] = []
    dest_created_ids: list[ObjectId] = []
    movements = []
    inserted_transfer_id = None

    try:
        for entry in consolidated:
            pid = entry["productId"]
            qty = entry["qty"]

            src_before_doc = adb.warehouseStocks.find_one(
                {"warehouseId": payload.fromWarehouseId, "productId": pid}
            )
            src_before = int(src_before_doc.get("quantity", 0)) if src_before_doc else 0

            updated_src = _atomic_deduct_stock(adb, payload.fromWarehouseId, pid, qty, now)
            if not updated_src:
                raise HTTPException(
                    400,
                    f"Insufficient available stock for '{pid}' in '{payload.fromWarehouseId}'",
                )
            source_debited.append((updated_src["_id"], qty))

            if simulate_failure:
                raise RuntimeError(
                    "Simulated mid-transfer failure after source stock deduction to verify compensation"
                )

            dst = adb.warehouseStocks.find_one(
                {"warehouseId": payload.toWarehouseId, "productId": pid}
            )
            dst_before = int(dst.get("quantity", 0)) if dst else 0
            if dst:
                adb.warehouseStocks.update_one(
                    {"_id": dst["_id"]},
                    {"$inc": {"quantity": qty}, "$set": {"updatedAt": now}},
                )
                dest_credited.append((dst["_id"], -qty))
            else:
                ins = adb.warehouseStocks.insert_one(
                    {
                        "warehouseId": payload.toWarehouseId,
                        "productId": pid,
                        "quantity": qty,
                        "reservedQty": 0,
                        "createdAt": now,
                        "updatedAt": now,
                    }
                )
                dest_created_ids.append(ins.inserted_id)

            movements.extend(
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
                ]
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

        adb.stockMovements.insert_many(movements)
        res = adb.stockTransfers.insert_one(
            {
                "transferId": transfer_id,
                "fromWarehouseId": payload.fromWarehouseId,
                "toWarehouseId": payload.toWarehouseId,
                "items": consolidated,
                "status": "completed",
                "transferDate": now,
                "notes": payload.notes,
                "createdAt": now,
            }
        )
        inserted_transfer_id = res.inserted_id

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
        _compensate_stock_deltas(adb, dest_credited, utc_now())
        for sid in dest_created_ids:
            adb.warehouseStocks.delete_one({"_id": sid})
        _compensate_stock_deltas(adb, source_debited, utc_now())
        adb.stockMovements.delete_many({"referenceId": transfer_id})
        if inserted_transfer_id is not None:
            adb.stockTransfers.delete_one({"_id": inserted_transfer_id})
        raise
    except Exception as exc:
        _compensate_stock_deltas(adb, dest_credited, utc_now())
        for sid in dest_created_ids:
            adb.warehouseStocks.delete_one({"_id": sid})
        _compensate_stock_deltas(adb, source_debited, utc_now())
        adb.stockMovements.delete_many({"referenceId": transfer_id})
        if inserted_transfer_id is not None:
            adb.stockTransfers.delete_one({"_id": inserted_transfer_id})
        raise HTTPException(
            500,
            f"Transfer failed; stock quantities restored via compensating recovery: {exc}",
        )
