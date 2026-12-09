"""Seed the Smart Apparel roster with synthetic employee records."""

import argparse
import json
import random
from collections import Counter
from datetime import datetime, timedelta, timezone
from itertools import islice
from uuid import NAMESPACE_URL, uuid5

from pymongo import UpdateOne
from pymongo.errors import OperationFailure, PyMongoError

from features import LINE_GRADE_MIX
from workforce import FACTORY_ZONE
from workforce_schemas import EmployeeDetails
from workforce_store import StoreConflict, StoreUnavailable, WorkforceStore


BATCH_SIZE = 1_000


def sample_employees(count, active_count, now):
    rng = random.Random(5017)
    work_date = now.astimezone(FACTORY_ZONE).date()
    grades = tuple(LINE_GRADE_MIX)
    grade_weights = tuple(LINE_GRADE_MIX.values())

    for number in range(1, count + 1):
        grade = rng.choices(grades, weights=grade_weights, k=1)[0]
        preferred_shift = rng.choices(("Day", "Night", "Either"), weights=(40, 40, 20), k=1)[0]
        last_shift = None
        if rng.random() < 0.90:
            last_shift = {
                "date": work_date - timedelta(days=rng.randint(1, 14)),
                "shift": rng.choice(("Day", "Night")),
            }

        employee = EmployeeDetails(
            full_name=f"Sample Employee {number:06d}",
            grade=grade,
            last_shift=last_shift,
            preferred_shift=preferred_shift,
            active=number <= active_count,
        )
        yield {
            "_id": str(uuid5(NAMESPACE_URL, f"smart-apparel/sample-employees/v1/{number}")),
            **employee.model_dump(mode="json"),
            "employment_type": "long_term_contract",
            "revision": 1,
            "created_at": now,
            "updated_at": now,
        }


def save_batch(store, employees):
    writes = [
        UpdateOne({"_id": employee["_id"]}, {"$setOnInsert": employee}, upsert=True)
        for employee in employees
    ]

    def write(db, session):
        result = db.employees.bulk_write(writes, ordered=False, session=session)
        if result.upserted_count:
            # Commit the roster revision together with the inserted employees.
            store._advance_revision(db, session)
        return result.upserted_count

    return store._transact(write)


def preview(employees):
    grade_counts = Counter()
    active = 0
    for index, employee in enumerate(employees, start=1):
        grade_counts[employee["grade"]] += 1
        active += int(employee["active"])
        if index <= 3:
            print(json.dumps({
                key: employee[key] for key in ("full_name", "grade", "last_shift", "preferred_shift", "active")
            }))
    total = sum(grade_counts.values())
    print(f"Dry run: {total:,} records, {active:,} active, {total - active:,} inactive.")
    print("Grades: " + ", ".join(f"{grade}={grade_counts[grade]:,}" for grade in LINE_GRADE_MIX))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=1_000, help="Number of sample records to seed (default: 1000).")
    parser.add_argument(
        "--active-count", type=int, default=1_000,
        help="Number of newly inserted sample employees available for scheduling (default: 1000).",
    )
    parser.add_argument("--dry-run", action="store_true", help="Validate and preview the dataset without opening MongoDB.")
    args = parser.parse_args(argv)
    if args.count < 1:
        parser.error("--count must be at least 1.")
    if not 0 <= args.active_count <= args.count:
        parser.error("--active-count must be between 0 and --count.")

    employees = sample_employees(args.count, args.active_count, datetime.now(timezone.utc))
    if args.dry_run:
        preview(employees)
        return 0

    store = WorkforceStore()
    processed = inserted = 0
    try:
        print(f"Seeding up to {args.count:,} sample employees in batches of {BATCH_SIZE:,}.", flush=True)
        target = store.db.name
        print(f"MongoDB database: {target}; collection: employees.", flush=True)
        while batch := list(islice(employees, BATCH_SIZE)):
            inserted += save_batch(store, batch)
            processed += len(batch)
            print(f"{processed:,}/{args.count:,} processed | {inserted:,} inserted", flush=True)
    except (StoreUnavailable, StoreConflict) as exc:
        print(f"Stopped after {processed:,} processed records. {exc}")
        return 1
    except OperationFailure as exc:
        print(f"MongoDB rejected the batch (code {exc.code}). Processed: {processed:,}. Re-run to resume.")
        return 1
    except PyMongoError as exc:
        print(f"MongoDB connection or write failed ({type(exc).__name__}). Processed: {processed:,}. Re-run to resume.")
        return 1
    except KeyboardInterrupt:
        print(f"Interrupted after {processed:,} processed records. Re-run to resume.")
        return 130
    finally:
        store.close()

    print(f"Done: {inserted:,} inserted; {processed - inserted:,} already existed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
