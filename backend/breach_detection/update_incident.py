from getpass import getuser

from .incident_report import (
    IncidentNotFoundError,
    InvalidIncidentStatusError,
    update_incident_status as update_status,
)


def update_incident_status(incident_id, new_status, reason=None):
    return update_status(
        incident_id=incident_id,
        new_status=new_status,
        changed_by=f"cli:{getuser()}",
        reason=reason,
    )


if __name__ == "__main__":
    print("===== UPDATE INCIDENT STATUS =====")
    incident_id = input("Enter Incident ID: ")
    new_status = input(
        "Enter status (OPEN / INVESTIGATING / RESOLVED): "
    )

    try:
        incident = update_incident_status(incident_id, new_status)
    except IncidentNotFoundError:
        print("Incident not found!")
    except InvalidIncidentStatusError as error:
        print(error)
    else:
        print("Incident status updated successfully!")
        print("Incident ID:", incident["incident_id"])
        print("New status:", incident["status"])
