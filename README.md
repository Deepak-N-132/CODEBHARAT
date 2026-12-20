# The Consent Paradox (CodeBharat 2026)

Unified Privacy Governance & Security Command Center implementing the full advanced blueprint:

- **Consent Intelligence (M1):** Purpose-specific consent (`marketing_sms`, `order_service`, `support_response`, `analytics`) with versioning, expiry, downstream withdrawal propagation, history, and PBAC/ABAC Policy Evaluation Engine.
- **Data Erasure Intelligence (M2):** Regex/schema PII discovery inventory, graph-based data lineage visualization, exact identity resolution, preview-first erasure workflow, approved-policy execution on disposable `test_seed_app`, honest partial-exception reporting (statutory orders, immutable backups, append-only logs), and HMAC-SHA256 signed erasure certificates.
- **Cybersecurity Intelligence (M3):** Pure-NumPy **Isolation Forest** anomaly detection, explainable multi-factor weighted risk scoring, 15-minute actor/session event correlation, exact **Export Manifest** tracking, controlled incident response actions (`INVESTIGATING`, `CONTAINED` + actor freeze, `RESOLVED`, `FALSE_POSITIVE`), and status timeline.
- **Command Center & Tamper-Evident Audit (M4):** Authenticated role-aware React + TypeScript + Vite + Tailwind + Recharts dashboard wired live to FastAPI, plus unified HMAC-SHA256 hash-chained audit logs with live tamper-detection verification.

## Demo Credentials (Synthetic Only)

| Role | Username | Password | Scope |
| --- | --- | --- | --- |
| DPO Admin | `admin` | `admin123` | Full governance, tamper test, execution, response |
| Security Responder | `responder` | `resp123` | Incident investigation, containment, simulation |
| Privacy Operator | `operator` | `oper123` | Consent, inventory, erasure execution |
| Customer | `user_402` | `customer123` | Own consent, lineage, erasure & audit events |

## Quick Start Commands (Windows PowerShell)

### 0. Reset / Re-seed disposable test dataset (optional)
Original `seed_app/` is never modified; all mutations target `test_seed_app/`.
```powershell
python test_seed_app\seed.py
```

### 1. Start the FastAPI Privacy Governance Backend (Port 8000)
```powershell
python -m uvicorn backend.main:app --reload --port 8000
```
API docs: http://127.0.0.1:8000/docs

### 2. Start the disposable Seed Shop App (Port 8001, optional for live SMS forwarding)
```powershell
python run_seed_app_8001.py
```

### 3. Start the React Command Center UI (Port 5173)
```powershell
cd frontend
npm.cmd run dev
```
Open http://localhost:5173 in your browser. (Vite proxies `/api` directly to `http://127.0.0.1:8000`.)

### Production Frontend Build
```powershell
cd frontend
npm.cmd run build
```

## Judges' Demo Flow

1. Sign in as `admin` (`admin123`) on http://localhost:5173.
2. **Consent & Policy:** Grant `marketing_sms` for `user_402`, click **Attempt Marketing SMS** (HTTP 200 ALLOWED). Withdraw `marketing_sms` and click again (HTTP 403 BLOCKED). Inspect the Version History and Downstream Propagation Log.
3. **Inventory & Lineage:** View all 10 discovered PII sources and inspect `user_402`'s interactive node-link lineage graph.
4. **Erasure & Certs:** Submit an erasure request for `user_005` (or `user_402`), inspect mapped sources, execute approved policy, and view/download the HMAC-SHA256 signed certificate honestly listing retained exceptions.
5. **Breach Intel:** Click **Simulate Bulk Export Attack** to generate correlated reconnaissance + bulk export with an exact Export Manifest. Click **Investigate** to inspect the Isolation Forest anomaly score and weighted risk factor chart, then **Contain Actor** or **Resolve**.
6. **Audit Integrity:** Verify the HMAC-SHA256 chain is `INTACT & VERIFIED`, click **Test Tamper Detection** to confirm tampering is caught immediately, then click **Restore Test Probe**.
