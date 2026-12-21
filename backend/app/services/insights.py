from ..db import COLLECTIONS, client as default_client, db as default_db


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
    total_documents = 0
    total_indexes = 0
    validated_collections = 0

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
        required_fields = (
            validator.get("$jsonSchema", {}).get("required", []) if has_validator else []
        )
        total_documents += doc_count
        total_indexes += len(indexes)
        if has_validator:
            validated_collections += 1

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

    build_info = aclient.admin.command("buildInfo")
    return {
        "databaseName": adb.name,
        "summary": {
            "status": "connected",
            "mode": "standalone",
            "serverVersion": build_info.get("version", "unknown"),
            "totalCollections": len(overview),
            "totalDocuments": total_documents,
            "totalIndexes": total_indexes,
            "validatedCollections": validated_collections,
        },
        "collections": overview,
    }


def run_index_performance_demo(active_db=None) -> dict:
    """Safely compares IXSCAN vs COLLSCAN using explain('executionStats') without altering any index."""
    adb = active_db if active_db is not None else default_db

    sample_stock = adb.warehouseStocks.find_one()
    sample_wh = sample_stock["warehouseId"] if sample_stock else "WH-001"
    sample_pid = sample_stock["productId"] if sample_stock else "PRD-001"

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
            "Compare scanStage (IXSCAN vs COLLSCAN) and totalDocsExamined vs nReturned to observe index selectivity."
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
