
import re
import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


LOG_PATTERN = re.compile(
    r"(?P<timestamp>\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}) "
    r"admin=(?P<staff_id>\w+) "
    r"(?P<method>\w+) "
    r"(?P<endpoint>\S+) "
    r"rows=(?P<rows>\d+)"
)


@dataclass(frozen=True)
class LogScanResult:
    records: list
    malformed_lines: int
    source_file: Path


def parse_log_line(line, line_number=None, source_file=None):

    match = LOG_PATTERN.fullmatch(line.strip())

    if not match:
        return None

    data = match.groupdict()

    try:
        timestamp = datetime.strptime(
            data["timestamp"], "%Y-%m-%d %H:%M:%S"
        ).replace(tzinfo=timezone.utc)
    except ValueError:
        return None

    data["timestamp"] = timestamp
    data["rows"] = int(data["rows"])

    # Stable event ID based on the original log entry and its location.
    event_source = (
        f"{source_file or ''}|{line_number or ''}|{line.strip()}"
    )

    data["event_id"] = hashlib.sha256(
        event_source.encode("utf-8")
    ).hexdigest()

    data["line_number"] = line_number
    data["source_file"] = str(source_file) if source_file else None

    return data


def scan_access_logs(file_path):

    records = []
    malformed_lines = 0

    path = Path(file_path).resolve()

    with path.open("r", encoding="utf-8") as file:

        for line_number, line in enumerate(file, start=1):

            if not line.strip():
                continue

            record = parse_log_line(
                line,
                line_number=line_number,
                source_file=path,
            )

            if record:
                records.append(record)
            else:
                malformed_lines += 1

    return LogScanResult(
        records=records,
        malformed_lines=malformed_lines,
        source_file=path,
    )


def read_access_logs(file_path):
    return scan_access_logs(file_path).records
