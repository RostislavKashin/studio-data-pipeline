"""Generate synthetic studio visits."""

import argparse
import csv
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from studio_pipeline.csv_input import FIELDS

SEED = 42


def generate(path: Path, row_count: int, *, include_invalid: bool = False) -> None:
    rng = random.Random(SEED)
    start = datetime(2026, 1, 1, 9, tzinfo=timezone.utc)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(FIELDS)
        for index in range(row_count):
            timestamp = start + timedelta(days=index, hours=rng.randrange(10))
            cents = rng.randrange(50_000, 250_001)
            amount = f"{cents // 100}.{cents % 100:02d}"
            if include_invalid and index == 2:
                amount = "-50.00"
            writer.writerow(
                (
                    f"visit_{index + 1:05d}",
                    f"studio_{rng.randrange(1, 3):02d}",
                    f"trainer_{rng.randrange(1, 5):02d}",
                    timestamp.isoformat(timespec="seconds").replace("+00:00", "Z"),
                    rng.choice(("yoga", "pilates", "strength")),
                    amount,
                )
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--rows", type=int, default=8)
    parser.add_argument("--include-invalid", action="store_true", help="write an invalid amount on line 4")
    args = parser.parse_args()
    if args.rows < 0 or (args.include_invalid and args.rows < 3):
        parser.error("--rows must be non-negative and at least 3 with --include-invalid")
    generate(args.output, args.rows, include_invalid=args.include_invalid)


if __name__ == "__main__":
    main()
