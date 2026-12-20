
from datetime import timezone

import pytest

from backend.breach_detection.log_parser import (
    parse_log_line,
    read_access_logs,
    scan_access_logs,
)


VALID_LINE = (
    "2026-12-20 02:26:33 admin=staff_9 GET "
    "/api/admin/export?table=users rows=500"
)


def test_parse_log_line_includes_stable_evidence_and_utc_timestamp(tmp_path):
    source_file = tmp_path / "access.log"

    record = parse_log_line(
        VALID_LINE,
        line_number=4,
        source_file=source_file,
    )
    repeated = parse_log_line(
        VALID_LINE,
        line_number=4,
        source_file=source_file,
    )

    assert record["timestamp"].tzinfo == timezone.utc
    assert record["event_id"] == repeated["event_id"]
    assert record["source_file"] == str(source_file)
    assert record["line_number"] == 4
    assert (
        parse_log_line(VALID_LINE, line_number=5)["event_id"]
        != record["event_id"]
    )


@pytest.mark.parametrize(
    "line",
    [
        "2026-02-30 02:26:33 admin=staff_9 GET /api/users/1 rows=1",
        "2026-12-20 02:26:33 admin=staff_9 GET /api/users/1",
        "not a valid access log",
    ],
)
def test_parse_log_line_rejects_malformed_entries(line):
    assert parse_log_line(line) is None


def test_scan_counts_nonblank_malformed_lines_and_preserves_list_api(tmp_path):
    log_file = tmp_path / "access.log"
    log_file.write_text(
        f"\n{VALID_LINE}\nmalformed\n"
        "2026-02-30 02:26:33 admin=staff_9 GET /api/users/1 rows=1\n",
        encoding="utf-8",
    )

    result = scan_access_logs(log_file)

    assert len(result.records) == 1
    assert result.malformed_lines == 2
    assert result.source_file == log_file.resolve()
    assert read_access_logs(log_file) == result.records


def test_read_access_logs_surfaces_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_access_logs(tmp_path / "missing.log")
