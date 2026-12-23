# InventoryOps — Multi-Warehouse Inventory Management System

Full-stack DevOps project built with React 18 (Vite), FastAPI (PyMongo), standalone MongoDB 7 with persistent Docker named-volume storage, Nginx, Docker Compose, and a declarative Jenkins CI/CD pipeline.

## Application Modules
- **Authentication:** JWT login & session management
- **Dashboard:** Real-time counts, inventory valuation, low-stock alerts, and recent stock movements
- **Master & Stock CRUD:** Products, Warehouses, Suppliers, and Stock Records (`Available = Quantity − Reserved`)
- **Inventory Operations:** Sales Orders (live availability checks, stock deduction & cancellation restore), Purchase Orders (partial/full receiving), Stock Transfers (inter-warehouse transfers with failure recovery), and Stock Movements history
- **Optimization & Reports:** Transfer/restock recommendations and inventory/sales summary reports

## Local Startup (Docker Compose)
1. Copy `.env.example` to `.env` and customize values if needed (never commit `.env`).
2. Start the stack:
   ```bash
   docker compose up -d --build
   ```
3. Open `http://localhost:5173` (Nginx serves the React SPA and proxies `/api/*` and `/health` to FastAPI on port `8000`).

### Persistent MongoDB Storage
MongoDB stores data in the explicit Docker named volume `inventoryops_mongodb_data` mounted at `/data/db`. Normal container restarts or rebuilds (`docker compose up -d --build`) preserve all database records. Avoid `docker compose down -v` in normal workflows because `-v` deletes named volumes.

> **Demo login:** `admin` / `InventoryOps123!` — change these credentials in `.env` before deploying publicly.

## Folder Layout
```text
InventoryOps/
  backend/             FastAPI app, MongoDB $jsonSchema/indexes, pytest suite, Dockerfile
  frontend/            React 18 + Vite SPA, Nginx config, multi-stage Dockerfile
  docker-compose.yml   Standalone MongoDB 7 (named volume), backend, frontend
  Jenkinsfile          Declarative CI/CD pipeline
  .env.example         Environment template
```

---

## Jenkins CI/CD Pipeline

The root [Jenkinsfile](Jenkinsfile) defines a 7-stage declarative pipeline:

1. **Checkout** — Checks out source code from GitHub and computes the versioned image tag `<BUILD_NUMBER>-<SHORT_GIT_SHA>`.
2. **Backend Dependencies** — Builds an isolated Python 3.12 test image installing `backend/requirements.txt` and `backend/requirements-dev.txt`.
3. **Backend Tests** — Starts an ephemeral standalone MongoDB 7 container on an isolated CI Docker network, verifies connectivity, and runs `pytest -v -rs` (zero skipped tests).
4. **Frontend Dependencies** — Runs reproducible `npm ci` in `frontend/` (using host `npm` if present, or an isolated `node:20-alpine` container otherwise).
5. **Frontend Build** — Runs `npm run build` to verify the Vite production bundle compiles cleanly.
6. **Docker Image Build** — Builds production images from the existing `backend/Dockerfile` and `frontend/Dockerfile`, tagged with both `<BUILD_NUMBER>-<SHORT_SHA>` and `latest`.
7. **Docker Hub Push** — Runs **only** on the `main` branch when the `dockerhub-credentials` Jenkins credential is configured; pushes versioned tags (and optionally `latest`) for both backend and frontend images, then logs out.

Ephemeral CI containers, networks, and temporary test images are always cleaned up in the `post { always }` block without touching persistent Docker volumes.

### Jenkins Prerequisites
- Jenkins LTS installed (Linux host or Dockerized Jenkins controller/agent).
- Docker Engine accessible to the Jenkins agent user (`docker` CLI working without interactive `sudo`).
- Git installed on the Jenkins agent.
- Optional: Node.js 20 + npm on the agent (if absent, the pipeline automatically runs `npm ci` and `npm run build` inside `node:20-alpine`).
- Outbound internet access to GitHub (`github.com`), PyPI, npm registry, and Docker Hub (`registry-1.docker.io`).

### Required Jenkins Plugins
Install these standard plugins via **Manage Jenkins → Plugins → Available plugins**:
- **Pipeline** (`workflow-aggregator`) — Declarative pipeline support.
- **Git** (`git`) — Repository checkout.
- **GitHub** (`github`) — GitHub webhook trigger (`GitHub hook trigger for GITScm polling`).
- **Credentials Binding** (`credentials-binding`) — Secure `withCredentials(...)` injection for Docker Hub login.
- **Timestamper** (`timestamper`) — Build log timestamps (`options { timestamps() }`).

### Required Jenkins Credentials
Create **one** Jenkins credential before enabling Docker Hub publishing:
1. Go to **Manage Jenkins → Credentials → System → Global credentials → Add Credentials**.
2. Set **Kind**: `Username with password`.
3. Set **Scope**: `Global`.
4. Set **Username**: your Docker Hub username.
5. Set **Password**: a Docker Hub **Personal Access Token** (recommended over your account password, with Read & Write permissions).
6. Set **ID**: `dockerhub-credentials` *(must match `DOCKERHUB_CREDENTIALS_ID` in `Jenkinsfile`)*.
7. Save. Never commit credentials or tokens into `Jenkinsfile` or Git.

### How to Create the Jenkins Pipeline Job
1. Open Jenkins and click **New Item**.
2. Enter a name (e.g., `InventoryOps-CI-CD`), select **Pipeline**, and click **OK**.
3. Under **Build Triggers**, check **GitHub hook trigger for GITScm polling**.
4. Under **Pipeline**:
   - **Definition:** `Pipeline script from SCM`
   - **SCM:** `Git`
   - **Repository URL:** `https://github.com/Umair-Ahmad-1234/InventoryOps.git`
   - **Branches to build:** `*/main`
   - **Script Path:** `Jenkinsfile`
5. Click **Save**.

### Automatic Triggering (Poll SCM)
Because local Jenkins instances cannot receive public GitHub webhooks, the `Jenkinsfile` configures automatic SCM polling every 2 minutes:
```groovy
triggers {
    pollSCM('H/2 * * * *')
}
```
When new commits are pushed to `main`, Jenkins detects them automatically on its next poll cycle and runs the full CI/CD pipeline. If you deploy Jenkins on a publicly reachable server, you can additionally enable a GitHub webhook pointing to `<YOUR_JENKINS_BASE_URL>/github-webhook/`.

### Interpreting Stage Failures
| Failing Stage | Common Cause | What to Check |
|---|---|---|
| **Checkout** | Invalid repo URL or branch mismatch | Verify SCM URL and branch (`*/main`) |
| **Backend Dependencies** | `pip install` failure or Docker daemon unavailable | Check `backend/requirements*.txt` and Docker access |
| **Backend Tests** | Failing `pytest` assertion or standalone MongoDB startup issue | Inspect pytest traceback and CI MongoDB logs |
| **Frontend Dependencies** | `package.json` / `package-lock.json` out of sync | Run `npm install` locally in `frontend/` and commit lockfile |
| **Frontend Build** | JSX/CSS/Vite syntax or import error | Run `npm run build` locally to reproduce |
| **Docker Image Build** | Dockerfile error or missing build context file | Run `docker build ./backend` and `docker build ./frontend` locally |
| **Docker Hub Push** | Invalid Docker Hub token or permissions | Verify `dockerhub-credentials` in Jenkins |
