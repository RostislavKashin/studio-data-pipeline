import logging
import os
from datetime import timedelta
from pathlib import Path

from airflow.exceptions import AirflowFailException
from airflow.sdk import dag, task
from airflow.timetables.trigger import CronTriggerTimetable

from studio_pipeline.csv_input import FileFormatError
from studio_pipeline.importer import import_file, refresh_summary

logger = logging.getLogger(__name__)


@dag(
    dag_id="studio_visits_daily",
    schedule=CronTriggerTimetable("0 6 * * *", timezone="UTC", run_immediately=False),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(seconds=30)},
)
def studio_visits_daily():
    @task
    def find_csv() -> list[str]:
        inbox = Path(os.environ["STUDIO_INBOX"])
        names = sorted(path.name for path in inbox.iterdir() if path.suffix == ".csv" and path.is_file())
        logger.info("Found %d CSV file(s): %s", len(names), names)
        return names

    @task(do_xcom_push=False)
    def process_files(names: list[str]) -> None:
        dsn = os.environ["STUDIO_DATABASE_URL"]
        inbox = Path(os.environ["STUDIO_INBOX"])
        bad_files = []
        for name in names:
            try:
                result = import_file(inbox / name, dsn)
            except FileFormatError as error:
                logger.error("file=%s result=failed reason=%s", name, error)
                bad_files.append(name)
                continue
            except Exception:
                logger.exception("file=%s result=failed", name)
                raise
            logger.info(
                "file=%s result=%s sha256=%s accepted=%d rejected=%d duplicates=%d conflicts=%d",
                name, result.status, result.sha256, result.accepted, result.rejected,
                result.duplicates, result.conflicts,
            )
        if bad_files:
            raise AirflowFailException(f"Invalid CSV structure: {', '.join(bad_files)}")

    @task(do_xcom_push=False)
    def build_summary() -> None:
        rows = refresh_summary(os.environ["STUDIO_DATABASE_URL"])
        logger.info("view=studio_daily_summary result=refreshed rows=%d", rows)

    process_files(find_csv()) >> build_summary()


studio_visits_daily()
