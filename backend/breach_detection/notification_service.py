
import json
import os
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
REPORT_FILE = str(BASE_DIR / "incident_report.json")
ALERT_FILE = str(BASE_DIR / "alerts.json")


def generate_alerts():
    if not os.path.exists(REPORT_FILE):
        print("Incident report not found!")
        return

    with open(REPORT_FILE, "r", encoding="utf-8") as file:
        report = json.load(file)

    alerts = []

    for incident in report["incidents"]:
        if incident["risk_level"] == "HIGH":

            alert = {
                "staff_id": incident["staff_id"],
                "activity": incident["activity"],
                "risk_level": incident["risk_level"],
                "affected_users": incident["affected_count"],
                "status": incident["status"],
                "message": "HIGH RISK SECURITY INCIDENT DETECTED",
                "created_at": datetime.now().isoformat()
            }

            alerts.append(alert)

    with open(ALERT_FILE, "w", encoding="utf-8") as file:
        json.dump(alerts, file, indent=4)

    print("\n===== SECURITY ALERTS =====")
    print("Total alerts generated:", len(alerts))

    for alert in alerts:
        print("\nALERT:", alert["message"])
        print("Staff ID:", alert["staff_id"])
        print("Risk:", alert["risk_level"])
        print("Affected users:", alert["affected_users"])
        print("Status:", alert["status"])

    print("\nAlerts saved to:", ALERT_FILE)


if __name__ == "__main__":
    generate_alerts()
