from datetime import timedelta
from ..db import db as default_db, parse_datetime, serialize, utc_now


def _date_conv(field_expr: str) -> dict:
    return {
        "$convert": {
            "input": field_expr,
            "to": "date",
            "onError": None,
            "onNull": None,
        }
    }


def _surplus_threshold_expr() -> dict:
    """Surplus threshold = max(reorderLevel * 2, reorderLevel + 10)."""
    reorder = {"$ifNull": ["$product.reorderLevel", 0]}
    return {"$max": [{"$multiply": [reorder, 2]}, {"$add": [reorder, 10]}]}


def get_dashboard_summary(active_db=None) -> dict:
    adb = active_db if active_db is not None else default_db

    product_count = adb.products.count_documents({})
    warehouse_count = adb.warehouses.count_documents({})
    supplier_count = adb.suppliers.count_documents({})
    sales_count = adb.salesOrders.count_documents({})
    purchase_count = adb.purchaseOrders.count_documents({})

    # Use $facet so lowStockCount reflects ALL qualifying low-stock records, not just $limit: 10
    facet_res = list(
        adb.warehouseStocks.aggregate(
            [
                {
                    "$addFields": {
                        "available": {
                            "$subtract": [
                                {"$ifNull": ["$quantity", 0]},
                                {"$ifNull": ["$reservedQty", 0]},
                            ]
                        }
                    }
                },
                {
                    "$lookup": {
                        "from": "products",
                        "localField": "productId",
                        "foreignField": "productId",
                        "as": "product",
                    }
                },
                {"$unwind": {"path": "$product", "preserveNullAndEmptyArrays": True}},
                {
                    "$lookup": {
                        "from": "warehouses",
                        "localField": "warehouseId",
                        "foreignField": "warehouseId",
                        "as": "warehouse",
                    }
                },
                {"$unwind": {"path": "$warehouse", "preserveNullAndEmptyArrays": True}},
                {
                    "$addFields": {
                        "inventoryValue": {
                            "$multiply": [
                                {"$ifNull": ["$quantity", 0]},
                                {"$ifNull": ["$product.unitPrice", 0]},
                            ]
                        },
                        "isLowStock": {
                            "$lte": ["$available", {"$ifNull": ["$product.reorderLevel", 0]}]
                        },
                    }
                },
                {
                    "$facet": {
                        "totals": [
                            {
                                "$group": {
                                    "_id": None,
                                    "totalUnits": {"$sum": {"$ifNull": ["$quantity", 0]}},
                                    "totalValue": {"$sum": "$inventoryValue"},
                                }
                            }
                        ],
                        "lowStockCount": [
                            {"$match": {"isLowStock": True}},
                            {"$count": "count"},
                        ],
                        "lowStockItems": [
                            {"$match": {"isLowStock": True}},
                            {"$sort": {"available": 1}},
                            {"$limit": 10},
                        ],
                    }
                },
            ]
        )
    )

    facet = facet_res[0] if facet_res else {}
    totals = facet.get("totals", [{}])
    totals_doc = totals[0] if totals else {}
    low_count_list = facet.get("lowStockCount", [])
    low_stock_count = low_count_list[0]["count"] if low_count_list else 0
    low_stock_items = facet.get("lowStockItems", [])

    recent_movements = list(adb.stockMovements.find().sort("date", -1).limit(8))

    return {
        "productCount": product_count,
        "warehouseCount": warehouse_count,
        "supplierCount": supplier_count,
        "salesOrderCount": sales_count,
        "purchaseOrderCount": purchase_count,
        "totalStockUnits": int(totals_doc.get("totalUnits", 0) or 0),
        "totalInventoryValue": round(float(totals_doc.get("totalValue", 0) or 0), 2),
        "lowStockCount": int(low_stock_count),
        "lowStockItems": serialize(low_stock_items),
        "recentMovements": serialize(recent_movements),
    }


def get_inventory_report(warehouse_id: str | None = None, category: str | None = None, active_db=None) -> dict:
    adb = active_db if active_db is not None else default_db
    pipeline = []
    if warehouse_id:
        pipeline.append({"$match": {"warehouseId": warehouse_id}})
    pipeline.extend(
        [
            {
                "$lookup": {
                    "from": "products",
                    "localField": "productId",
                    "foreignField": "productId",
                    "as": "product",
                }
            },
            {"$unwind": {"path": "$product", "preserveNullAndEmptyArrays": True}},
            {
                "$lookup": {
                    "from": "warehouses",
                    "localField": "warehouseId",
                    "foreignField": "warehouseId",
                    "as": "warehouse",
                }
            },
            {"$unwind": {"path": "$warehouse", "preserveNullAndEmptyArrays": True}},
        ]
    )
    if category:
        pipeline.append({"$match": {"product.category": category}})
    pipeline.extend(
        [
            {
                "$addFields": {
                    "available": {
                        "$subtract": [
                            {"$ifNull": ["$quantity", 0]},
                            {"$ifNull": ["$reservedQty", 0]},
                        ]
                    },
                    "inventoryValue": {
                        "$multiply": [
                            {"$ifNull": ["$quantity", 0]},
                            {"$ifNull": ["$product.unitPrice", 0]},
                        ]
                    },
                }
            },
            {
                "$project": {
                    "_id": 0,
                    "productId": 1,
                    "productName": "$product.name",
                    "category": "$product.category",
                    "warehouseId": 1,
                    "warehouseName": "$warehouse.name",
                    "quantity": 1,
                    "reservedQty": {"$ifNull": ["$reservedQty", 0]},
                    "available": 1,
                    "unitPrice": {"$ifNull": ["$product.unitPrice", 0]},
                    "inventoryValue": {"$round": ["$inventoryValue", 2]},
                    "reorderLevel": {"$ifNull": ["$product.reorderLevel", 0]},
                }
            },
            {"$sort": {"warehouseId": 1, "productId": 1}},
        ]
    )
    rows = list(adb.warehouseStocks.aggregate(pipeline))
    return {
        "rows": rows,
        "totalItems": len(rows),
        "totalValue": round(sum(float(x.get("inventoryValue", 0) or 0) for x in rows), 2),
    }


def get_stock_by_warehouse(active_db=None) -> dict:
    adb = active_db if active_db is not None else default_db
    pipeline = [
        {
            "$lookup": {
                "from": "products",
                "localField": "productId",
                "foreignField": "productId",
                "as": "product",
            }
        },
        {"$unwind": {"path": "$product", "preserveNullAndEmptyArrays": True}},
        {
            "$lookup": {
                "from": "warehouses",
                "localField": "warehouseId",
                "foreignField": "warehouseId",
                "as": "warehouse",
            }
        },
        {"$unwind": {"path": "$warehouse", "preserveNullAndEmptyArrays": True}},
        {
            "$addFields": {
                "qtyNum": {"$ifNull": ["$quantity", 0]},
                "resNum": {"$ifNull": ["$reservedQty", 0]},
                "available": {
                    "$subtract": [{"$ifNull": ["$quantity", 0]}, {"$ifNull": ["$reservedQty", 0]}]
                },
                "lineValue": {
                    "$multiply": [
                        {"$ifNull": ["$quantity", 0]},
                        {"$ifNull": ["$product.unitPrice", 0]},
                    ]
                },
            }
        },
        {
            "$group": {
                "_id": "$warehouseId",
                "warehouseName": {"$first": {"$ifNull": ["$warehouse.name", "$warehouseId"]}},
                "city": {"$first": {"$ifNull": ["$warehouse.city", ""]}},
                "capacity": {"$first": {"$ifNull": ["$warehouse.capacity", 0]}},
                "totalProducts": {"$sum": 1},
                "totalUnits": {"$sum": "$qtyNum"},
                "totalReserved": {"$sum": "$resNum"},
                "availableUnits": {"$sum": "$available"},
                "inventoryValue": {"$sum": "$lineValue"},
            }
        },
        {
            "$project": {
                "_id": 0,
                "warehouseId": "$_id",
                "warehouseName": 1,
                "city": 1,
                "capacity": 1,
                "totalProducts": 1,
                "totalUnits": 1,
                "totalReserved": 1,
                "availableUnits": 1,
                "inventoryValue": {"$round": ["$inventoryValue", 2]},
            }
        },
        {"$sort": {"inventoryValue": -1, "warehouseId": 1}},
    ]
    rows = list(adb.warehouseStocks.aggregate(pipeline))
    return {
        "rows": rows,
        "totalWarehouses": len(rows),
        "grandTotalUnits": sum(r["totalUnits"] for r in rows),
        "grandTotalValue": round(sum(float(r["inventoryValue"]) for r in rows), 2),
    }


def get_value_by_category(warehouse_id: str | None = None, active_db=None) -> dict:
    adb = active_db if active_db is not None else default_db
    pipeline = []
    if warehouse_id:
        pipeline.append({"$match": {"warehouseId": warehouse_id}})
    pipeline.extend(
        [
            {
                "$lookup": {
                    "from": "products",
                    "localField": "productId",
                    "foreignField": "productId",
                    "as": "product",
                }
            },
            {"$unwind": {"path": "$product", "preserveNullAndEmptyArrays": True}},
            {
                "$addFields": {
                    "category": {"$ifNull": ["$product.category", "Uncategorized"]},
                    "qtyNum": {"$ifNull": ["$quantity", 0]},
                    "priceNum": {"$ifNull": ["$product.unitPrice", 0]},
                    "lineValue": {
                        "$multiply": [
                            {"$ifNull": ["$quantity", 0]},
                            {"$ifNull": ["$product.unitPrice", 0]},
                        ]
                    },
                }
            },
            {
                "$group": {
                    "_id": "$category",
                    "productIds": {"$addToSet": "$productId"},
                    "totalQuantity": {"$sum": "$qtyNum"},
                    "totalValue": {"$sum": "$lineValue"},
                    "avgUnitPrice": {"$avg": "$priceNum"},
                }
            },
            {
                "$project": {
                    "_id": 0,
                    "category": "$_id",
                    "productCount": {"$size": "$productIds"},
                    "totalQuantity": 1,
                    "totalValue": {"$round": ["$totalValue", 2]},
                    "avgUnitPrice": {"$round": ["$avgUnitPrice", 2]},
                }
            },
            {"$sort": {"totalValue": -1, "category": 1}},
        ]
    )
    rows = list(adb.warehouseStocks.aggregate(pipeline))
    return {
        "rows": rows,
        "totalCategories": len(rows),
        "grandTotalValue": round(sum(float(r["totalValue"]) for r in rows), 2),
    }


def get_best_selling_products(
    start_date: str | None = None,
    end_date: str | None = None,
    warehouse_id: str | None = None,
    limit: int = 10,
    active_db=None,
) -> dict:
    adb = active_db if active_db is not None else default_db
    match_stage: dict = {"status": {"$in": ["confirmed", "completed"]}}
    if warehouse_id:
        match_stage["warehouseId"] = warehouse_id

    pipeline = [
        {"$match": match_stage},
        {"$addFields": {"parsedDate": _date_conv("$orderDate")}},
    ]
    date_filter = {}
    if start_date:
        date_filter["$gte"] = parse_datetime(start_date)
    if end_date:
        date_filter["$lte"] = parse_datetime(end_date)
    if date_filter:
        pipeline.append({"$match": {"parsedDate": date_filter}})

    pipeline.extend(
        [
            {"$unwind": "$items"},
            {
                "$lookup": {
                    "from": "products",
                    "localField": "items.productId",
                    "foreignField": "productId",
                    "as": "product",
                }
            },
            {"$unwind": {"path": "$product", "preserveNullAndEmptyArrays": True}},
            {
                "$addFields": {
                    "itemQty": {"$ifNull": ["$items.qty", 0]},
                    "itemPrice": {
                        "$ifNull": ["$items.unitPrice", {"$ifNull": ["$product.unitPrice", 0]}]
                    },
                }
            },
            {
                "$group": {
                    "_id": "$items.productId",
                    "productName": {"$first": {"$ifNull": ["$product.name", "$items.productId"]}},
                    "category": {"$first": {"$ifNull": ["$product.category", "Uncategorized"]}},
                    "unitsSold": {"$sum": "$itemQty"},
                    "revenue": {"$sum": {"$multiply": ["$itemQty", "$itemPrice"]}},
                    "orderCount": {"$sum": 1},
                }
            },
            {"$sort": {"unitsSold": -1, "revenue": -1, "_id": 1}},
            {"$limit": max(1, min(limit, 100))},
            {
                "$project": {
                    "_id": 0,
                    "productId": "$_id",
                    "productName": 1,
                    "category": 1,
                    "unitsSold": 1,
                    "revenue": {"$round": ["$revenue", 2]},
                    "orderCount": 1,
                }
            },
        ]
    )
    rows = list(adb.salesOrders.aggregate(pipeline))
    for idx, row in enumerate(rows, start=1):
        row["rank"] = idx
    return {
        "rows": rows,
        "totalUnitsSold": sum(r["unitsSold"] for r in rows),
        "totalRevenue": round(sum(float(r["revenue"]) for r in rows), 2),
    }


def get_slow_moving_products(
    days: int = 30, max_units_sold: int = 5, category: str | None = None, active_db=None
) -> dict:
    """Products whose total confirmed/completed sales units in the past `days` is <= `max_units_sold`."""
    adb = active_db if active_db is not None else default_db
    since = utc_now() - timedelta(days=max(1, days))

    pipeline = []
    if category:
        pipeline.append({"$match": {"category": category}})

    pipeline.extend(
        [
            {
                "$lookup": {
                    "from": "salesOrders",
                    "let": {"pid": "$productId"},
                    "pipeline": [
                        {"$match": {"status": {"$in": ["confirmed", "completed"]}}},
                        {"$addFields": {"parsedDate": _date_conv("$orderDate")}},
                        {"$match": {"parsedDate": {"$gte": since}}},
                        {"$unwind": "$items"},
                        {"$match": {"$expr": {"$eq": ["$items.productId", "$$pid"]}}},
                        {"$group": {"_id": None, "unitsSold": {"$sum": {"$ifNull": ["$items.qty", 0]}}}},
                    ],
                    "as": "salesStats",
                }
            },
            {
                "$lookup": {
                    "from": "warehouseStocks",
                    "localField": "productId",
                    "foreignField": "productId",
                    "as": "stocks",
                }
            },
            {
                "$addFields": {
                    "unitsSoldPeriod": {
                        "$ifNull": [{"$arrayElemAt": ["$salesStats.unitsSold", 0]}, 0]
                    },
                    "totalOnHand": {"$sum": "$stocks.quantity"},
                }
            },
            {"$match": {"unitsSoldPeriod": {"$lte": max_units_sold}}},
            {
                "$addFields": {
                    "velocityStatus": {
                        "$cond": [{"$eq": ["$unitsSoldPeriod", 0]}, "no-sales", "low-velocity"]
                    },
                    "tiedUpValue": {
                        "$round": [
                            {"$multiply": ["$totalOnHand", {"$ifNull": ["$unitPrice", 0]}]},
                            2,
                        ]
                    },
                }
            },
            {
                "$project": {
                    "_id": 0,
                    "productId": 1,
                    "productName": "$name",
                    "category": {"$ifNull": ["$category", "Uncategorized"]},
                    "unitPrice": {"$ifNull": ["$unitPrice", 0]},
                    "unitsSoldPeriod": 1,
                    "totalOnHand": 1,
                    "tiedUpValue": 1,
                    "velocityStatus": 1,
                }
            },
            {"$sort": {"unitsSoldPeriod": 1, "totalOnHand": -1, "productId": 1}},
        ]
    )
    rows = list(adb.products.aggregate(pipeline))
    return {
        "rule": f"Confirmed/completed units sold <= {max_units_sold} within the last {days} days",
        "days": days,
        "maxUnitsSold": max_units_sold,
        "totalSlowMoving": len(rows),
        "rows": rows,
    }


def get_monthly_sales_trends(
    start_date: str | None = None,
    end_date: str | None = None,
    warehouse_id: str | None = None,
    active_db=None,
) -> dict:
    adb = active_db if active_db is not None else default_db
    match_stage: dict = {"status": {"$in": ["confirmed", "completed"]}}
    if warehouse_id:
        match_stage["warehouseId"] = warehouse_id

    pipeline = [
        {"$match": match_stage},
        {"$addFields": {"parsedDate": _date_conv("$orderDate")}},
        {"$match": {"parsedDate": {"$ne": None}}},
    ]
    date_filter = {}
    if start_date:
        date_filter["$gte"] = parse_datetime(start_date)
    if end_date:
        date_filter["$lte"] = parse_datetime(end_date)
    if date_filter:
        pipeline.append({"$match": {"parsedDate": date_filter}})

    pipeline.extend(
        [
            {
                "$addFields": {
                    "month": {"$dateTrunc": {"date": "$parsedDate", "unit": "month"}},
                    "orderUnits": {"$sum": "$items.qty"},
                    "orderRevenue": {
                        "$ifNull": [
                            "$totalAmount",
                            {
                                "$sum": {
                                    "$map": {
                                        "input": {"$ifNull": ["$items", []]},
                                        "as": "it",
                                        "in": {
                                            "$multiply": [
                                                {"$ifNull": ["$$it.qty", 0]},
                                                {"$ifNull": ["$$it.unitPrice", 0]},
                                            ]
                                        },
                                    }
                                }
                            },
                        ]
                    },
                }
            },
            {
                "$group": {
                    "_id": "$month",
                    "orderCount": {"$sum": 1},
                    "unitsSold": {"$sum": "$orderUnits"},
                    "revenue": {"$sum": "$orderRevenue"},
                    "avgOrderValue": {"$avg": "$orderRevenue"},
                }
            },
            {"$sort": {"_id": 1}},
            {
                "$project": {
                    "_id": 0,
                    "month": {"$dateToString": {"format": "%Y-%m", "date": "$_id"}},
                    "orderCount": 1,
                    "unitsSold": 1,
                    "revenue": {"$round": ["$revenue", 2]},
                    "avgOrderValue": {"$round": ["$avgOrderValue", 2]},
                }
            },
        ]
    )
    rows = list(adb.salesOrders.aggregate(pipeline))
    return {
        "rows": rows,
        "totalOrders": sum(r["orderCount"] for r in rows),
        "totalUnits": sum(r["unitsSold"] for r in rows),
        "totalRevenue": round(sum(float(r["revenue"]) for r in rows), 2),
    }


def get_warehouse_surplus(warehouse_id: str | None = None, category: str | None = None, active_db=None) -> dict:
    adb = active_db if active_db is not None else default_db
    pipeline = []
    if warehouse_id:
        pipeline.append({"$match": {"warehouseId": warehouse_id}})
    pipeline.extend(
        [
            {
                "$lookup": {
                    "from": "products",
                    "localField": "productId",
                    "foreignField": "productId",
                    "as": "product",
                }
            },
            {"$unwind": "$product"},
            {
                "$lookup": {
                    "from": "warehouses",
                    "localField": "warehouseId",
                    "foreignField": "warehouseId",
                    "as": "warehouse",
                }
            },
            {"$unwind": "$warehouse"},
        ]
    )
    if category:
        pipeline.append({"$match": {"product.category": category}})
    pipeline.extend(
        [
            {
                "$addFields": {
                    "available": {
                        "$subtract": [
                            {"$ifNull": ["$quantity", 0]},
                            {"$ifNull": ["$reservedQty", 0]},
                        ]
                    },
                    "reorderLevel": {"$ifNull": ["$product.reorderLevel", 0]},
                    "surplusThreshold": _surplus_threshold_expr(),
                }
            },
            {"$addFields": {"surplusQty": {"$subtract": ["$available", "$surplusThreshold"]}}},
            {"$match": {"surplusQty": {"$gt": 0}}},
            {
                "$project": {
                    "_id": 0,
                    "productId": 1,
                    "productName": "$product.name",
                    "category": {"$ifNull": ["$product.category", "Uncategorized"]},
                    "warehouseId": 1,
                    "warehouseName": "$warehouse.name",
                    "quantity": 1,
                    "reservedQty": {"$ifNull": ["$reservedQty", 0]},
                    "available": 1,
                    "reorderLevel": 1,
                    "surplusThreshold": 1,
                    "surplusQty": 1,
                }
            },
            {"$sort": {"surplusQty": -1, "warehouseId": 1}},
        ]
    )
    rows = list(adb.warehouseStocks.aggregate(pipeline))
    return {
        "rule": "Surplus = Available Stock - max(reorderLevel * 2, reorderLevel + 10) where > 0",
        "totalSurplusRecords": len(rows),
        "totalSurplusUnits": sum(r["surplusQty"] for r in rows),
        "rows": rows,
    }


def get_low_stock_report(warehouse_id: str | None = None, category: str | None = None, active_db=None) -> dict:
    adb = active_db if active_db is not None else default_db
    pipeline = []
    if warehouse_id:
        pipeline.append({"$match": {"warehouseId": warehouse_id}})
    pipeline.extend(
        [
            {
                "$lookup": {
                    "from": "products",
                    "localField": "productId",
                    "foreignField": "productId",
                    "as": "product",
                }
            },
            {"$unwind": "$product"},
            {
                "$lookup": {
                    "from": "warehouses",
                    "localField": "warehouseId",
                    "foreignField": "warehouseId",
                    "as": "warehouse",
                }
            },
            {"$unwind": "$warehouse"},
        ]
    )
    if category:
        pipeline.append({"$match": {"product.category": category}})
    pipeline.extend(
        [
            {
                "$addFields": {
                    "available": {
                        "$subtract": [
                            {"$ifNull": ["$quantity", 0]},
                            {"$ifNull": ["$reservedQty", 0]},
                        ]
                    },
                    "reorderLevel": {"$ifNull": ["$product.reorderLevel", 0]},
                    "targetLevel": _surplus_threshold_expr(),
                }
            },
            {"$match": {"$expr": {"$lte": ["$available", "$reorderLevel"]}}},
            {
                "$addFields": {
                    "shortfall": {"$max": [{"$subtract": ["$targetLevel", "$available"]}, 1]},
                    "severity": {
                        "$cond": [
                            {"$lte": ["$available", 0]},
                            "critical",
                            {
                                "$cond": [
                                    {"$lte": ["$available", {"$divide": ["$reorderLevel", 2]}]},
                                    "high",
                                    "medium",
                                ]
                            },
                        ]
                    },
                }
            },
            {
                "$project": {
                    "_id": 0,
                    "productId": 1,
                    "productName": "$product.name",
                    "category": {"$ifNull": ["$product.category", "Uncategorized"]},
                    "warehouseId": 1,
                    "warehouseName": "$warehouse.name",
                    "quantity": 1,
                    "reservedQty": {"$ifNull": ["$reservedQty", 0]},
                    "available": 1,
                    "reorderLevel": 1,
                    "shortfall": 1,
                    "severity": 1,
                }
            },
            {
                "$facet": {
                    "totalCount": [{"$count": "count"}],
                    "rows": [{"$sort": {"available": 1, "shortfall": -1}}],
                }
            },
        ]
    )
    res = list(adb.warehouseStocks.aggregate(pipeline))
    facet = res[0] if res else {}
    total_count = facet["totalCount"][0]["count"] if facet.get("totalCount") else 0
    return {
        "totalLowStock": int(total_count),
        "rows": facet.get("rows", []),
    }


# ---------------------------------------------------------------------------
# Phase 8: Database-Driven Stock Optimization Engine
# ---------------------------------------------------------------------------

def get_optimization_suggestions(active_db=None) -> dict:
    adb = active_db if active_db is not None else default_db

    # Only include records with valid product and warehouse relationships (inner unwind)
    records = list(
        adb.warehouseStocks.aggregate(
            [
                {
                    "$lookup": {
                        "from": "products",
                        "localField": "productId",
                        "foreignField": "productId",
                        "as": "product",
                    }
                },
                {"$unwind": "$product"},
                {
                    "$lookup": {
                        "from": "warehouses",
                        "localField": "warehouseId",
                        "foreignField": "warehouseId",
                        "as": "warehouse",
                    }
                },
                {"$unwind": "$warehouse"},
                {
                    "$addFields": {
                        "available": {
                            "$subtract": [
                                {"$ifNull": ["$quantity", 0]},
                                {"$ifNull": ["$reservedQty", 0]},
                            ]
                        },
                        "reorderLevel": {"$ifNull": ["$product.reorderLevel", 0]},
                        "surplusThreshold": _surplus_threshold_expr(),
                    }
                },
                {
                    "$project": {
                        "_id": 0,
                        "productId": 1,
                        "productName": "$product.name",
                        "category": {"$ifNull": ["$product.category", "Uncategorized"]},
                        "unitPrice": {"$ifNull": ["$product.unitPrice", 0]},
                        "warehouseId": 1,
                        "warehouseName": "$warehouse.name",
                        "quantity": {"$ifNull": ["$quantity", 0]},
                        "reservedQty": {"$ifNull": ["$reservedQty", 0]},
                        "available": 1,
                        "reorderLevel": 1,
                        "surplusThreshold": 1,
                    }
                },
            ]
        )
    )

    suppliers = list(adb.suppliers.find().sort("leadTimeDays", 1))
    preferred_supplier = suppliers[0] if suppliers else None

    low_alerts = []
    surplus_list = []
    surplus_by_product: dict[str, list[dict]] = {}

    for rec in records:
        avail = int(rec["available"])
        reorder = int(rec["reorderLevel"])
        threshold = int(rec["surplusThreshold"])

        if avail <= reorder:
            deficit = max(threshold - avail, 1)
            priority = "critical" if avail <= 0 else ("high" if avail <= reorder / 2 else "medium")
            low_alerts.append(
                {
                    **rec,
                    "deficitQty": deficit,
                    "priority": priority,
                }
            )
        elif avail > threshold:
            surplus_qty = avail - threshold
            entry = {**rec, "surplusQty": surplus_qty, "remainingSurplus": surplus_qty}
            surplus_list.append(entry)
            surplus_by_product.setdefault(rec["productId"], []).append(entry)

    for items in surplus_by_product.values():
        items.sort(key=lambda x: x["remainingSurplus"], reverse=True)

    # Sort alerts so critical shortages get surplus first
    priority_rank = {"critical": 0, "high": 1, "medium": 2}
    low_alerts.sort(key=lambda x: (priority_rank[x["priority"]], x["available"]))

    transfer_recs = []
    purchase_recs = []

    for alert in low_alerts:
        pid = alert["productId"]
        needed = int(alert["deficitQty"])
        candidates = [
            s
            for s in surplus_by_product.get(pid, [])
            if s["warehouseId"] != alert["warehouseId"] and s["remainingSurplus"] > 0
        ]

        for cand in candidates:
            if needed <= 0:
                break
            move_qty = min(needed, int(cand["remainingSurplus"]))
            if move_qty <= 0:
                continue
            cand["remainingSurplus"] -= move_qty
            needed -= move_qty
            transfer_recs.append(
                {
                    "type": "transfer",
                    "priority": alert["priority"],
                    "productId": pid,
                    "productName": alert["productName"],
                    "fromWarehouseId": cand["warehouseId"],
                    "fromWarehouseName": cand["warehouseName"],
                    "toWarehouseId": alert["warehouseId"],
                    "toWarehouseName": alert["warehouseName"],
                    "suggestedQty": move_qty,
                    "sourceAvailable": cand["available"],
                    "sourceSurplus": cand["surplusQty"],
                    "destAvailable": alert["available"],
                    "destReorderLevel": alert["reorderLevel"],
                    "reason": (
                        f"{alert['warehouseName']} has {alert['available']} available "
                        f"(<= reorder level {alert['reorderLevel']}); {cand['warehouseName']} has "
                        f"{cand['surplusQty']} surplus units above its safe buffer ({cand['surplusThreshold']})."
                    ),
                }
            )

        if needed > 0:
            sup_id = preferred_supplier["supplierId"] if preferred_supplier else None
            sup_name = preferred_supplier["name"] if preferred_supplier else "No supplier configured"
            lead_time = int(preferred_supplier.get("leadTimeDays", 0) or 0) if preferred_supplier else None
            unit_cost = float(alert.get("unitPrice", 0) or 0)
            purchase_recs.append(
                {
                    "type": "purchase",
                    "priority": alert["priority"],
                    "productId": pid,
                    "productName": alert["productName"],
                    "warehouseId": alert["warehouseId"],
                    "warehouseName": alert["warehouseName"],
                    "suggestedQty": needed,
                    "available": alert["available"],
                    "reorderLevel": alert["reorderLevel"],
                    "supplierId": sup_id,
                    "supplierName": sup_name,
                    "leadTimeDays": lead_time,
                    "estimatedCost": round(unit_cost * needed, 2),
                    "reason": (
                        f"{alert['warehouseName']} needs {needed} additional units "
                        f"(available {alert['available']} <= reorder {alert['reorderLevel']}) and no other warehouse "
                        f"has sufficient remaining surplus."
                        + (
                            f" Recommended fastest supplier: {sup_name} ({lead_time}-day lead time)."
                            if preferred_supplier
                            else " Add a supplier to issue a purchase order."
                        )
                    ),
                }
            )

    clean_surplus = [
        {k: v for k, v in s.items() if k != "remainingSurplus"} for s in surplus_list
    ]

    return {
        "summary": {
            "lowStockAlertCount": len(low_alerts),
            "surplusWarehouseCount": len(clean_surplus),
            "transferRecommendationCount": len(transfer_recs),
            "purchaseRecommendationCount": len(purchase_recs),
        },
        "lowStockAlerts": low_alerts,
        "surplusWarehouses": clean_surplus,
        "transferRecommendations": transfer_recs,
        "purchaseRecommendations": purchase_recs,
    }
