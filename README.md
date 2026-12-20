# RevokeMap — The Consent Paradox

Privacy Governance & Security Command Center built on the synthetic dataset (`test_seed_app/`):

- **Consent Intelligence:** Purpose-specific consent (`marketing_sms`, `order_service`, `support_response`, `analytics`) with versioning, expiry, downstream withdrawal propagation, version history, and PBAC/ABAC Policy Evaluation Engine.
- **Data Erasure & Lineage:** Regex/schema PII discovery inventory, interactive data lineage graph, exact identity resolution, preview-first erasure workflow, approved-policy execution on disposable `test_seed_app`, honest partial-exception reporting (statutory orders, immutable backups, append-only logs), and HMAC-SHA256 signed evidence certificates.
- **Breach Intelligence:** Pure-NumPy **Isolation Forest** anomaly detection, explainable multi-factor weighted risk scoring, 15-minute actor/session event correlation, exact **Export Manifest** tracking, controlled incident response actions (`INVESTIGATING`, `CONTAINED` + actor freeze, `RESOLVED`, `FALSE_POSITIVE`), and status timeline.
- **Command Center & Tamper-Evident Audit:** Role-aware React + TypeScript + Vite + Tailwind + Recharts dashboard wired live to FastAPI, plus unified HMAC-SHA256 hash-chained audit logs with live tamper-detection verification.

## Access Roles (Create Your Own Account)

No default usernames or passwords are hardcoded or shipped. On first launch, open **Create Account** on the login page to register with your **Full Name**, **Email Address**, **Role**, and a strong password (stored hashed in local SQLite `test_seed_app/.governance.sqlite3`).

| Role | Scope |
| --- | --- |
| `admin` | Full governance, tamper test, erasure execution, incident response |
| `responder` | Incident investigation, containment, log sync & simulation |
| `operator` | Consent management, PII inventory, erasure execution |
| `customer` | Own consent, lineage, erasure & audit events (linked to a real `subject_id` from `test_seed_app/shop.db`) |

## Quick Start Commands (Windows PowerShell)

### 0. Install Python Backend Dependencies
```powershell
python -m pip install -r requirements.txt numpy
```

### 1. Reset / Re-seed disposable test dataset (optional)
Original `seed_app/` is never modified; all mutations target `test_seed_app/`.
```powershell
python test_seed_app\seed.py
```

### 2. Start the FastAPI Privacy Governance Backend (Port 8000)
```powershell
python -m uvicorn backend.main:app --reload --port 8000
```
API docs: http://127.0.0.1:8000/docs

### 3. Start the disposable Seed Shop App (Port 8001, optional for live SMS forwarding)
```powershell
python run_seed_app_8001.py
```

### 4. Start the React UI (Port 5173)
```powershell
cd frontend
npm run dev
```
Open http://localhost:5173 in your browser. (Vite proxies `/api` directly to `http://127.0.0.1:8000`.)

### Production Frontend Build
```powershell
cd frontend
npm run build
```

## Core Workflow

1. **Create Account & Sign In:** Register using your full name, email address, role, and a strong password, then sign in on http://localhost:5173.
2. **Consent Management:** Grant or withdraw purpose-specific consents for a dataset user, test **Attempt Marketing SMS** (HTTP 200 ALLOWED vs HTTP 403 BLOCKED), and inspect Version History, Propagation Logs, and the PBAC/ABAC Policy Sandbox.
3. **Data Lineage & Inventory:** Inspect discovered PII sources and trace any subject's interactive lineage graph.
4. **Data Erasure & Retention:** Create a preview request by User ID, email, or phone; inspect mapped locations and the 6-stage workflow timeline; execute approved policy on `test_seed_app`; and view/download the HMAC-SHA256 signed evidence certificate honestly listing retained exceptions.
5. **Breach Intelligence:** Sync access logs or simulate a bulk export to inspect correlated incidents, Isolation Forest evaluation metrics, weighted risk factor breakdown, and controlled status/containment actions.
6. **Audit Logs:** Verify the HMAC-SHA256 hash chain, inspect event metadata, filter by date/type/outcome, export CSV, and (as `admin`) test tamper detection and restore the synthetic probe.
