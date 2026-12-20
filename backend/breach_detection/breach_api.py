"""Standalone-compatible Breach Detection API router and app."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent
REPORT_FILE = BASE_DIR / "incident_report.json"
ALERT_FILE = BASE_DIR / "alerts.json"
VALID_STATUSES = ["OPEN", "INVESTIGATING", "CONTAINED", "RESOLVED", "FALSE_POSITIVE"]


class StatusUpdate(BaseModel):
    status: str


def read_json_file(file_path: Path):
    if not file_path.exists():
        return None
    with open(file_path, "r", encoding="utf-8") as file:
        return json.load(file)


router = APIRouter(prefix="/api/breach/legacy", tags=["Breach Detection (Legacy Files)"])


@router.get("/incidents")
def get_incidents():
    report = read_json_file(REPORT_FILE)
    if report is None:
        return {"report_generated_at": None, "total_incidents": 0, "incidents": []}
    return report


@router.get("/alerts")
def get_alerts():
    alerts = read_json_file(ALERT_FILE)
    if alerts is None:
        return {"total_alerts": 0, "alerts": []}
    return {"total_alerts": len(alerts), "alerts": alerts}


@router.get("/summary")
def get_summary():
    report = read_json_file(REPORT_FILE)
    incidents = report.get("incidents", []) if report else []
    return {
        "total_incidents": len(incidents),
        "high_risk": sum(1 for item in incidents if item.get("risk_level") == "HIGH"),
        "open": sum(1 for item in incidents if item.get("status") == "OPEN"),
        "investigating": sum(1 for item in incidents if item.get("status") == "INVESTIGATING"),
        "resolved": sum(1 for item in incidents if item.get("status") == "RESOLVED"),
    }


@router.put("/incidents/{incident_key}/status")
def update_incident_status_api(incident_key: str, update: StatusUpdate):
    new_status = update.status.upper()
    if new_status not in VALID_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid incident status. Choose one of: {', '.join(VALID_STATUSES)}.",
        )
    report = read_json_file(REPORT_FILE)
    if report is None:
        raise HTTPException(status_code=404, detail="Incident report not found")

    for incident in report.get("incidents", []):
        if incident.get("incident_id") == incident_key or incident.get("staff_id") == incident_key:
            incident["status"] = new_status
            with open(REPORT_FILE, "w", encoding="utf-8") as file:
                json.dump(report, file, indent=4)
            return {
                "message": "Incident status updated successfully",
                "incident_id": incident.get("incident_id"),
                "staff_id": incident.get("staff_id"),
                "status": new_status,
            }

    raise HTTPException(status_code=404, detail="Incident not found")


# Preserve standalone FastAPI app entry point for backwards compatibility.
app = FastAPI(title="Breach Detection API (Standalone)")
app.include_router(router)


@app.get("/")
def home():
    return {"message": "Breach Detection API is running"}
