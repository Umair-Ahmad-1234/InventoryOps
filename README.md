# InventoryOps — Multi-Warehouse Inventory Management System

Starter full-stack scaffold for the Advanced DBMS + DevOps project. Includes React/Vite UI, FastAPI REST API, MongoDB, Docker Compose, a single-node MongoDB replica set (for transactions), and environment files.


## Starter screens
- Login (demo account)
- Dashboard / summary cards
- Products (CRUD)
- Warehouses (CRUD)
- Suppliers (CRUD)
- Sales Orders (CRUD)
- Purchase Orders (CRUD)
- Stock Transfers (transaction-based)
- Reports (inventory/low-stock)

## Demo login
- Username: `admin`
- Password: `InventoryOps123!`

**Change these credentials before deploying anywhere public.** This scaffold is for development and class demos; authentication is intentionally simple and should be hardened before production use.

## Config files to customize later
- Root `.env`: Docker service/database name, MongoDB URI, JWT secret, demo login credentials, port mappings.
- `backend/.env.example`: backend settings when running locally outside Docker.
- `frontend/src/config.js`: API base URL if frontend is run outside Compose.

## Folder layout
```
InventoryOps/
  frontend/        React app and screens
  backend/        FastAPI API, DB models/operations
  docker-compose.yml
  .env
```

See setup steps in a later walkthrough; for now this bundle is ready to unzip and inspect.
