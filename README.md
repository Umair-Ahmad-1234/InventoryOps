# InventoryOps — Multi-Warehouse Inventory Management System

Full-stack Advanced DBMS + DevOps project built with React 18 (Vite), FastAPI (PyMongo), MongoDB 7 (single-node replica set `rs0` for ACID multi-document transactions), Nginx, Docker Compose, and a declarative Jenkins CI/CD pipeline.

## Application Modules
- **Authentication:** JWT login & session validation
- **Dashboard:** Real-time counts, inventory valuation, `$facet` exact low-stock alerts, recent movements
- **Master & Stock CRUD:** Products, Warehouses, Suppliers, Stock Records (`Available = Quantity − Reserved`)
- **Transactional Workflows:** Sales Orders (atomic deduction & cancellation restore), Purchase Orders (partial/full atomic receiving), Stock Transfers (ACID multi-document transactions), append-only Stock Movements audit trail
- **Analytics & Optimization:** 8 MongoDB aggregation reports (`$group`, `$lookup`, `$dateTrunc`, `$facet`, `$expr`) and database-driven Stock Optimization
- **Database Insights (`/db-insights`):** Live collection explorer, indexes, `$jsonSchema` validation demo, `explain("executionStats")` benchmark, and ACID commit/rollback demos

## Local Startup (Docker Compose)
1. Copy `.env.example` to `.env` and customize values if needed (never commit `.env`).
2. Start the stack:
   ```bash
   docker compose up -d --build
   ```
3. Open `http://localhost:5173` (Nginx serves the React SPA and proxies `/api/*` and `/health` to FastAPI on port `8000`).

> **Demo login:** `admin` / `InventoryOps123!` — change these credentials in `.env` before deploying publicly.

## Folder Layout
```text
InventoryOps/
  backend/             FastAPI app, MongoDB $jsonSchema/indexes, pytest suite, Dockerfile
  frontend/            React 18 + Vite SPA, Nginx config, multi-stage Dockerfile
  docker-compose.yml   MongoDB 7 (rs0), mongo-init, backend, frontend
  Jenkinsfile          Declarative CI/CD pipeline
  .env.example         Environment template
```

---

## Jenkins CI/CD Pipeline

The root [Jenkinsfile](Jenkinsfile) defines a 7-stage declarative pipeline:

1. **Checkout** — Checks out source code from GitHub and computes the versioned image tag `<BUILD_NUMBER>-<SHORT_GIT_SHA>`.
2. **Backend Dependencies** — Builds an isolated Python 3.12 test image installing `backend/requirements.txt` and `backend/requirements-dev.txt`.
3. **Backend Tests** — Starts an ephemeral MongoDB 7 replica set (`rs0`) on an isolated CI Docker network, waits for `isWritablePrimary == true`, verifies `rs0` readiness, and runs `pytest -v -rs` (all 13 tests, zero skipped).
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

> If `dockerhub-credentials` is not configured yet, builds on `main` will still run all test and build stages and safely skip the `Docker Hub Push` stage with a clear log notice.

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

*(Optional: For branch/PR validation across multiple branches, create a **Multibranch Pipeline** pointing to the same GitHub repository; the `Docker Hub Push` stage automatically restricts publishing to `main`.)*

### GitHub Webhook Configuration
To trigger Jenkins automatically on every push to GitHub:
1. Ensure your Jenkins server is reachable from GitHub over HTTPS/HTTP (if running Jenkins locally on your laptop, expose it temporarily via a secure reverse proxy/tunnel or host Jenkins on a reachable VM).
2. Open your GitHub repository → **Settings → Webhooks → Add webhook**.
3. Configure:
   - **Payload URL:** `<YOUR_JENKINS_BASE_URL>/github-webhook/` *(include the trailing slash; replace `<YOUR_JENKINS_BASE_URL>` with your actual Jenkins URL)*.
   - **Content type:** `application/json`
   - **Secret:** *(optional — if set, configure the matching webhook secret in Manage Jenkins → System → GitHub Server)*.
   - **Which events would you like to trigger this webhook?:** `Just the push event`.
   - **Active:** checked.
4. Click **Add webhook** and verify the **Recent Deliveries** tab returns HTTP `200`.

### How to Run the Pipeline
- **Automatic trigger:** Push a commit to `main` on GitHub — the webhook triggers Jenkins automatically.
- **Manual trigger:** Open the job in Jenkins and click **Build Now** (first run) or **Build with Parameters** to customize:
  - `BACKEND_IMAGE_NAME` (default: `inventoryops-backend`)
  - `FRONTEND_IMAGE_NAME` (default: `inventoryops-frontend`)
  - `PUSH_LATEST_TAG` (default: `true`)

### Interpreting Stage Failures
| Failing Stage | Common Cause | What to Check |
|---|---|---|
| **Checkout** | Invalid repo URL, branch mismatch, or private repo auth | Verify SCM URL, branch (`*/main`), and GitHub access |
| **Backend Dependencies** | `pip install` failure or Docker daemon unavailable | Check `backend/requirements*.txt`, network/PyPI access, and Jenkins agent Docker permissions |
| **Backend Tests** | Failing `pytest` assertion, `$jsonSchema`/index error, or MongoDB `rs0` init timeout | Inspect pytest traceback and MongoDB `rs0` startup logs in Jenkins Console Output |
| **Frontend Dependencies** | `package.json` / `package-lock.json` out of sync | Run `npm install` locally in `frontend/` and commit updated lockfile so `npm ci` succeeds |
| **Frontend Build** | JSX/CSS/Vite syntax or import error | Review Vite error output in stage logs and run `npm run build` locally |
| **Docker Image Build** | Dockerfile error or missing build context file | Run `docker build ./backend` and `docker build ./frontend` locally to reproduce |
| **Docker Hub Push** | Invalid Docker Hub token, expired credentials, or wrong repository namespace | Verify `dockerhub-credentials` username & access token permissions in Jenkins |
