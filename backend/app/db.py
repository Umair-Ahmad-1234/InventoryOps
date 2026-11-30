import os
from pymongo import MongoClient

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/inventoryops_db?replicaSet=rs0")
DB_NAME = os.getenv("MONGO_DB_NAME", "inventoryops_db")
client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
db = client[DB_NAME]

def init_indexes():
    db.products.create_index("sku", unique=True, sparse=True)
    db.warehouseStocks.create_index([("warehouseId", 1), ("productId", 1)], unique=True)
    db.stockMovements.create_index([("productId", 1), ("date", -1)])
    db.salesOrders.create_index("orderDate")
    db.purchaseOrders.create_index("orderDate")
