import csv
import io
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

FIELDS = ("visit_id", "studio_id", "trainer_id", "visited_at", "service_type", "amount")
TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)
AMOUNT = re.compile(r"[0-9]{1,10}(?:\.[0-9]{1,2})?")


class FileFormatError(ValueError):
    """The CSV cannot be interpreted as a complete input file."""


class RowValidationError(ValueError):
    """A data record has invalid field values."""


@dataclass(frozen=True)
class Visit:
    visit_id: str
    studio_id: str
    trainer_id: str
    visited_at: datetime
    service_type: str
    amount: Decimal


@dataclass(frozen=True)
class CsvRecord:
    line_number: int
    raw_content: str
    values: list[str]


def iter_records(contents: bytes) -> Iterator[CsvRecord]:
    try:
        decoded = contents.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise FileFormatError("expected a UTF-8 CSV") from error
    if "\x00" in decoded:
        raise FileFormatError("CSV contains a NUL byte")

    raw_lines: list[str] = []

    def track_lines() -> Iterator[str]:
        for line in io.StringIO(decoded, newline=""):
            raw_lines.append(line)
            yield line

    reader = csv.reader(track_lines(), strict=True)
    try:
        if tuple(next(reader, [])) != FIELDS:
            raise FileFormatError(f"expected header: {','.join(FIELDS)}")
        while True:
            raw_lines.clear()
            start = reader.line_num + 1
            values = next(reader, None)
            if values is None:
                return
            yield CsvRecord(start, "".join(raw_lines), values)
    except csv.Error as error:
        raise FileFormatError(f"malformed CSV near line {reader.line_num}: {error}") from error


def validate_record(values: list[str]) -> Visit:
    if len(values) != len(FIELDS):
        raise RowValidationError(f"expected {len(FIELDS)} fields, got {len(values)}")
    fields = dict(zip(FIELDS, (value.strip() for value in values), strict=True))
    for key, value in fields.items():
        if not value:
            raise RowValidationError(f"{key}: required")
    for key in ("visit_id", "studio_id", "trainer_id", "service_type"):
        if len(fields[key]) > 64:
            raise RowValidationError(f"{key}: maximum length is 64 characters")

    timestamp = fields["visited_at"]
    try:
        if not TIMESTAMP.fullmatch(timestamp):
            raise ValueError
        visited_at = datetime.fromisoformat(timestamp).astimezone(timezone.utc)
    except (ValueError, OverflowError) as error:
        raise RowValidationError("visited_at: expected a valid ISO 8601 timestamp with timezone") from error

    amount = fields["amount"]
    if not AMOUNT.fullmatch(amount):
        raise RowValidationError("amount: expected a non-negative RUB amount with up to 2 decimal places")
    return Visit(
        visit_id=fields["visit_id"],
        studio_id=fields["studio_id"],
        trainer_id=fields["trainer_id"],
        visited_at=visited_at,
        service_type=fields["service_type"],
        amount=Decimal(amount),
    )
