from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from studio_pipeline.csv_input import FileFormatError, RowValidationError, iter_records, validate_record
from studio_pipeline.generate import generate

DEMO = Path(__file__).resolve().parents[1] / "data/inbox/demo.csv"
GOOD = ["visit_01", "studio_01", "trainer_01", "2026-01-02T00:15:00+03:00", "yoga", " 10.01 "]
HEADER = b"visit_id,studio_id,trainer_id,visited_at,service_type,amount\r\n"


def test_normalizes_timestamp_and_preserves_cents():
    visit = validate_record(GOOD)
    assert visit.amount == Decimal("10.01")
    assert isinstance(visit.amount, Decimal)
    assert visit.visited_at == datetime(2026, 1, 1, 21, 15, tzinfo=timezone.utc)


@pytest.mark.parametrize("index", range(len(GOOD)))
def test_required_fields(index):
    values = GOOD.copy()
    field = HEADER.decode().strip().split(",")[index]
    values[index] = " "
    with pytest.raises(RowValidationError, match=f"{field}: required"):
        validate_record(values)


@pytest.mark.parametrize(
    "timestamp",
    ["2026-02-29T12:00:00Z", "2026-01-01T10:00:00", "2026-01-01T10:00:00+00:60",
     "0001-01-01T00:00:00+23:00", "2026-01-01T24:00:00Z", "2026-01-01"],
)
def test_rejects_bad_timestamp(timestamp):
    values = [*GOOD[:3], timestamp, *GOOD[4:]]
    with pytest.raises(RowValidationError, match="visited_at:"):
        validate_record(values)


@pytest.mark.parametrize("amount", ["-0.01", "0.001", "10,20", "NaN", "Infinity", "1e2", "10000000000.00"])
def test_rejects_bad_amount(amount):
    with pytest.raises(RowValidationError, match="amount:"):
        validate_record([*GOOD[:-1], amount])


@pytest.mark.parametrize("amount", ["0", "0.1", "9999999999.99"])
def test_accepts_amount_within_database_limits(amount):
    assert validate_record([*GOOD[:-1], amount]).amount == Decimal(amount)


def test_rejects_wrong_number_of_fields():
    with pytest.raises(RowValidationError, match="expected 6 fields, got 5"):
        validate_record(GOOD[:-1])


def test_rejects_overlong_id():
    with pytest.raises(RowValidationError, match="visit_id: maximum length"):
        validate_record(["v" * 65, *GOOD[1:]])


@pytest.mark.parametrize("contents", [b"", b"visit_id,studio_id\n", HEADER + b"\xff", HEADER + b"\x00", HEADER + b'"unterminated'])
def test_rejects_invalid_file_structure(contents):
    with pytest.raises(FileFormatError):
        list(iter_records(contents))


def test_preserves_line_numbers_and_original_multiline_record():
    raw = 'v,s,t,2026-01-01T12:00:00Z,"yoga,\r\nadvanced",10.10\r\n'
    first, blank, last = list(iter_records(b"\xef\xbb\xbf" + HEADER + raw.encode() + b"\r\na,b"))
    assert first.line_number == 2
    assert first.raw_content == raw
    assert first.values[4] == "yoga,\r\nadvanced"
    assert (blank.line_number, blank.values, blank.raw_content) == (4, [], "\r\n")
    assert (last.line_number, last.raw_content) == (5, "a,b")


def test_demo_can_be_regenerated_byte_for_byte(tmp_path):
    generated = tmp_path / "demo.csv"
    generate(generated, 8, include_invalid=True)
    assert generated.read_bytes() == DEMO.read_bytes()
