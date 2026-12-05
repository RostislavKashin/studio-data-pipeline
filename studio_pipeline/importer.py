import hashlib
from dataclasses import astuple, dataclass
from pathlib import Path

import psycopg

from studio_pipeline.csv_input import FIELDS, RowValidationError, iter_records, validate_record


@dataclass(frozen=True)
class ImportResult:
    status: str
    sha256: str
    accepted: int
    rejected: int
    duplicates: int
    conflicts: int


def import_file(path: Path, dsn: str) -> ImportResult:
    contents = path.read_bytes()
    sha256 = hashlib.sha256(contents).hexdigest()
    with psycopg.connect(dsn) as db:
        claimed = db.execute(
            """INSERT INTO processed_files (sha256, file_name) VALUES (%s, %s)
               ON CONFLICT (sha256) DO NOTHING RETURNING sha256""",
            (sha256, path.name),
        ).fetchone()
        if claimed is None:
            counts = db.execute(
                """SELECT accepted, rejected, duplicates, conflicts
                   FROM processed_files WHERE sha256 = %s""",
                (sha256,),
            ).fetchone()
            return ImportResult("skipped", sha256, *counts)

        accepted = rejected = duplicates = conflicts = 0
        for record in iter_records(contents):
            source = (sha256, record.line_number, record.raw_content)
            try:
                visit = validate_record(record.values)
            except RowValidationError as error:
                db.execute(
                    """INSERT INTO rejected_rows (file_sha256, line_number, raw_content, reason)
                       VALUES (%s, %s, %s, %s)""",
                    (*source, str(error)),
                )
                rejected += 1
                continue

            values = astuple(visit)
            inserted = db.execute(
                """INSERT INTO visits (visit_id, studio_id, trainer_id, visited_at, service_type,
                                       amount, file_sha256, line_number)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (visit_id) DO NOTHING RETURNING visit_id""",
                (*values, sha256, record.line_number),
            ).fetchone()
            if inserted is not None:
                accepted += 1
                continue

            existing = db.execute(
                """SELECT studio_id, trainer_id, visited_at, service_type, amount
                   FROM visits WHERE visit_id = %s""",
                (visit.visit_id,),
            ).fetchone()
            differences = [
                field for field, stored, incoming in zip(FIELDS[1:], existing, values[1:], strict=True)
                if stored != incoming
            ]
            if not differences:
                duplicates += 1
                continue

            db.execute(
                """INSERT INTO visit_conflicts
                       (file_sha256, line_number, raw_content, visit_id, different_fields)
                   VALUES (%s, %s, %s, %s, %s)""",
                (*source, visit.visit_id, differences),
            )
            conflicts += 1
            rejected += 1

        db.execute(
            """UPDATE processed_files SET accepted = %s, rejected = %s, duplicates = %s,
                     conflicts = %s, processed_at = clock_timestamp() WHERE sha256 = %s""",
            (accepted, rejected, duplicates, conflicts, sha256),
        )
        return ImportResult("processed", sha256, accepted, rejected, duplicates, conflicts)


def refresh_summary(dsn: str) -> int:
    with psycopg.connect(dsn) as db:
        db.execute("REFRESH MATERIALIZED VIEW studio_daily_summary")
        return db.execute("SELECT count(*) FROM studio_daily_summary").fetchone()[0]
