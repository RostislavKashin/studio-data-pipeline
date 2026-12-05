import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from studio_pipeline.csv_input import FIELDS, FileFormatError
from studio_pipeline.importer import import_file, refresh_summary

pytestmark = pytest.mark.integration
SQL_DIR = Path(__file__).resolve().parents[1] / "sql"
DEMO = SQL_DIR.parent / "data/inbox/demo.csv"
HEADER = ",".join(FIELDS) + "\n"
FIRST = "v1,s1,t1,2026-01-01T23:00:00Z,yoga,100.00\n"
INVALID = 'v2,s1,t1,2026-01-02T12:00:00Z,"yoga",-0.01\n'
SECOND = "v3,s1,t1,2026-01-02T12:00:00Z,yoga,12.00\n"


@pytest.fixture
def dsn():
    base_dsn = os.getenv("TEST_DATABASE_URL")
    if not base_dsn:
        pytest.skip("set TEST_DATABASE_URL to run PostgreSQL integration tests")
    schema_name = f"test_{uuid4().hex}"
    schema = sql.Identifier(schema_name)
    test_dsn = make_conninfo(base_dsn, options=f"-c search_path={schema_name}")
    with psycopg.connect(base_dsn, autocommit=True) as db:
        db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        try:
            with psycopg.connect(test_dsn) as test_db:
                for name in ("01_schema.sql", "02_daily_report.sql"):
                    test_db.execute((SQL_DIR / name).read_text(encoding="utf-8"))
            yield test_dsn
        finally:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


def write_csv(directory, filename, *rows):
    path = directory / filename
    path.write_text(HEADER + "".join(rows), encoding="utf-8")
    return path


def counts(dsn):
    with psycopg.connect(dsn) as db:
        return db.execute(
            """SELECT (SELECT count(*) FROM processed_files), (SELECT count(*) FROM visits),
                      (SELECT count(*) FROM rejected_rows), (SELECT count(*) FROM visit_conflicts)"""
        ).fetchone()


def test_demo_import_and_same_content_under_a_new_name(dsn, tmp_path):
    result = import_file(DEMO, dsn)
    assert (result.status, result.accepted, result.rejected) == ("processed", 7, 1)
    assert counts(dsn) == (1, 7, 1, 0)
    with psycopg.connect(dsn) as db:
        file_row = db.execute("SELECT sha256, file_name, accepted, rejected FROM processed_files").fetchone()
        assert file_row == (result.sha256, "demo.csv", 7, 1)
        rejects = db.execute("SELECT line_number, raw_content, reason FROM rejected_rows").fetchall()
        assert rejects == [(4, DEMO.read_text().splitlines(keepends=True)[3],
                            "amount: expected a non-negative RUB amount with up to 2 decimal places")]
        assert db.execute("SELECT sum(amount) FROM visits").fetchone() == (Decimal("9341.22"),)

    renamed = tmp_path / "renamed.csv"
    renamed.write_bytes(DEMO.read_bytes())
    repeated = import_file(renamed, dsn)
    assert (repeated.status, repeated.sha256, repeated.accepted, repeated.rejected) == ("skipped", result.sha256, 7, 1)
    assert counts(dsn) == (1, 7, 1, 0)


def test_duplicate_and_conflict_across_files(dsn, tmp_path):
    exact = "v1,s1,t1,2026-01-02T02:00:00+03:00,yoga,100\n"
    conflict = "v1,s1,t2,2026-01-01T23:00:00Z,yoga,99.99\n"
    import_file(write_csv(tmp_path, "first.csv", FIRST), dsn)
    path = write_csv(tmp_path, "second.csv", exact, conflict, SECOND)
    result = import_file(path, dsn)
    assert (result.accepted, result.rejected, result.duplicates, result.conflicts) == (1, 1, 1, 1)
    assert import_file(path, dsn).status == "skipped"
    assert counts(dsn) == (2, 2, 0, 1)
    with psycopg.connect(dsn) as db:
        assert db.execute("SELECT trainer_id, amount FROM visits WHERE visit_id = 'v1'").fetchone() == ("t1", Decimal("100.00"))
        assert db.execute(
            "SELECT file_sha256, line_number, raw_content, visit_id, different_fields FROM visit_conflicts"
        ).fetchone() == (result.sha256, 3, conflict, "v1", ["trainer_id", "amount"])


def test_database_error_rolls_back_file_and_all_rows(dsn, tmp_path):
    path = write_csv(tmp_path, "retry.csv", FIRST, INVALID, SECOND)
    with psycopg.connect(dsn) as db:
        db.execute(
            """CREATE FUNCTION fail_import() RETURNS trigger LANGUAGE plpgsql AS $$
               BEGIN
                   RAISE EXCEPTION 'injected database error';
               END;
               $$;
               CREATE TRIGGER reject_third_visit BEFORE INSERT ON visits
                   FOR EACH ROW WHEN (NEW.visit_id = 'v3') EXECUTE FUNCTION fail_import();"""
        )
    with pytest.raises(psycopg.errors.RaiseException, match="injected database error"):
        import_file(path, dsn)
    assert counts(dsn) == (0, 0, 0, 0)
    with psycopg.connect(dsn) as db:
        db.execute("DROP TRIGGER reject_third_visit ON visits")
    result = import_file(path, dsn)
    assert (result.status, result.accepted, result.rejected) == ("processed", 2, 1)
    assert counts(dsn) == (1, 2, 1, 0)


def test_malformed_csv_rolls_back_earlier_records(dsn, tmp_path):
    path = write_csv(tmp_path, "bad.csv", FIRST, INVALID, '"unterminated\n')
    with pytest.raises(FileFormatError, match="malformed CSV"):
        import_file(path, dsn)
    assert counts(dsn) == (0, 0, 0, 0)


def test_unreadable_file_leaves_no_journal_entry(dsn, tmp_path):
    with pytest.raises(FileNotFoundError):
        import_file(tmp_path / "missing.csv", dsn)
    assert counts(dsn) == (0, 0, 0, 0)


def test_concurrent_imports_claim_same_file_once(dsn, tmp_path):
    path = write_csv(tmp_path, "concurrent.csv", FIRST, INVALID)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: import_file(path, dsn), range(2)))
    assert sorted(result.status for result in results) == ["processed", "skipped"]
    assert counts(dsn) == (1, 1, 1, 0)


def test_report_uses_utc_days_and_a_seven_calendar_day_window(dsn, tmp_path):
    path = write_csv(
        tmp_path, "window.csv", FIRST,
        "v2,s1,t1,2026-01-02T01:00:00+03:00,yoga,3.00\n",
        "v3,s1,t1,2026-01-04T00:00:00Z,yoga,25.00\n",
        "v4,s1,t1,2026-01-08T00:00:00Z,yoga,7.00\n",
        "v5,s2,t2,2026-01-08T00:00:00Z,yoga,5.00\n",
    )
    import_file(path, dsn)
    assert refresh_summary(dsn) == 4
    with psycopg.connect(dsn) as db:
        assert db.execute(
            """SELECT studio_id, visit_day, visits, revenue_rub, revenue_7d_rub
               FROM studio_daily_summary ORDER BY studio_id, visit_day"""
        ).fetchall() == [
            ("s1", date(2026, 1, 1), 2, Decimal("103.00"), Decimal("103.00")),
            ("s1", date(2026, 1, 4), 1, Decimal("25.00"), Decimal("128.00")),
            ("s1", date(2026, 1, 8), 1, Decimal("7.00"), Decimal("32.00")),
            ("s2", date(2026, 1, 8), 1, Decimal("5.00"), Decimal("5.00")),
        ]
