from pymongo import MongoClient
from bson import ObjectId
from datetime import datetime, timezone, timedelta
import time
import csv
import os

import metrics
from config import (
    MONGO_URI,
    CURRENT_DATABASE,
    COLLECTION_NAME,
)


# ============================================================
# Configuration
# ============================================================

RETENTION_DAYS = 1
RETENTION_SECONDS = int(os.getenv("RETENTION_SECONDS", RETENTION_DAYS * 86400))
BATCH_SIZE = int(os.getenv("BATCH_SIZE", 150000))
SLEEP_SECONDS = 1

CURRENT_RETENTION_METRICS_FILE = (
    "metrics/current_retention_metrics.csv"
)


# ============================================================
# Metrics
# ============================================================

def initialize_metrics_file():
    """
    Create the current retention metrics CSV and write the
    header if the file does not already exist.
    """

    directory = os.path.dirname(
        CURRENT_RETENTION_METRICS_FILE
    )

    if directory:
        os.makedirs(
            directory,
            exist_ok=True
        )

    file_exists = os.path.exists(
        CURRENT_RETENTION_METRICS_FILE
    )

    if (
        not file_exists
        or os.path.getsize(
            CURRENT_RETENTION_METRICS_FILE
        ) == 0
    ):

        with open(
            CURRENT_RETENTION_METRICS_FILE,
            "w",
            newline=""
        ) as file:

            writer = csv.writer(file)

            writer.writerow([
                "timestamp",
                "cutoff",
                "eligible_backlog",
                "oldest_eligible_timestamp",
                "retention_lag_days",
                "retention_lag_seconds"
            ])


DELETE_METRICS_FILE = "metrics/current_retention_deletes.csv"


def record_delete_batch(deleted, duration):
    """Append one row per delete batch (count, duration, rate)."""
    os.makedirs(os.path.dirname(DELETE_METRICS_FILE), exist_ok=True)
    new = not os.path.exists(DELETE_METRICS_FILE) or os.path.getsize(DELETE_METRICS_FILE) == 0
    with open(DELETE_METRICS_FILE, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["timestamp", "deleted_count", "delete_duration_s", "delete_rate_docs_per_s"])
        rate = deleted / duration if duration > 0 else 0
        w.writerow([datetime.now(timezone.utc).isoformat(), deleted, f"{duration:.3f}", f"{rate:.1f}"])
        f.flush()


def record_retention_metrics(
    cutoff,
    eligible_count,
    oldest_timestamp,
    retention_lag_days
):
    """
    Append the current retention state to CSV.
    """

    timestamp = datetime.now(
        timezone.utc
    )

    with open(
        CURRENT_RETENTION_METRICS_FILE,
        "a",
        newline=""
    ) as file:

        writer = csv.writer(file)

        writer.writerow([
            timestamp.isoformat(),
            cutoff.isoformat(),
            eligible_count,
            (
                oldest_timestamp.isoformat()
                if oldest_timestamp
                else ""
            ),
            f"{retention_lag_days:.6f}",
            f"{retention_lag_days * 86400:.1f}"
        ])

        file.flush()


# ============================================================
# Main
# ============================================================

def main():

    initialize_metrics_file()

    client = MongoClient(MONGO_URI)

    collection = client[
        CURRENT_DATABASE
    ][COLLECTION_NAME]

    print("Connected to MongoDB")
    print(
        f"Target: "
        f"{CURRENT_DATABASE}.{COLLECTION_NAME}"
    )
    print(
        f"Retention: {RETENTION_DAYS} day"
    )
    print(
        f"Batch size: {BATCH_SIZE}"
    )
    print(
        f"Metrics file: "
        f"{CURRENT_RETENTION_METRICS_FILE}"
    )
    print()

    total_deleted = 0
    script_start = time.perf_counter()
    batch_number = 0

    try:

        while True:

            # -------------------------------------------------
            # Calculate current retention cutoff
            # -------------------------------------------------

            cutoff = (
                datetime.now(timezone.utc)
                - timedelta(seconds=RETENTION_SECONDS)
            )

            cutoff_id = ObjectId.from_datetime(
                cutoff
            )

            print(
                f"\nRetention cutoff: "
                f"{cutoff.isoformat()}"
            )

            # -------------------------------------------------
            # Measure current deletion backlog
            # -------------------------------------------------

            oldest_eligible = collection.find_one(
                {
                    "_id": {
                        "$lt": cutoff_id
                    }
                },
                {
                    "_id": 1
                },
                sort=[
                    ("_id", 1)
                ]
            )

            eligible_count = collection.count_documents(
                {
                    "_id": {
                        "$lt": cutoff_id
                    }
                }
            )

            # -------------------------------------------------
            # Calculate retention lag
            # -------------------------------------------------

            if oldest_eligible:

                oldest_id = oldest_eligible["_id"]

                oldest_timestamp = (
                    oldest_id.generation_time
                )

                retention_lag = (
                    cutoff - oldest_timestamp
                ).total_seconds()

                retention_lag_days = (
                    retention_lag / 86400
                )

                print(
                    f"Eligible backlog : "
                    f"{eligible_count}"
                )

                print(
                    f"Oldest eligible : "
                    f"{oldest_timestamp}"
                )

                print(
                    f"Retention lag   : "
                    f"{retention_lag_days:.2f} days"
                )

            else:

                oldest_timestamp = None
                retention_lag_days = 0.0

                print(
                    "Eligible backlog : 0"
                )

                print(
                    "Retention lag   : 0.00 days"
                )

            # -------------------------------------------------
            # Record retention metrics
            # -------------------------------------------------

            record_retention_metrics(
                cutoff,
                eligible_count,
                oldest_timestamp,
                retention_lag_days
            )

            # -------------------------------------------------
            # Fetch deletion batch
            # -------------------------------------------------

            batch_start = time.perf_counter()

            docs = list(
                collection
                .find(
                    {
                        "_id": {
                            "$lt": cutoff_id
                        }
                    },
                    {
                        "_id": 1
                    }
                )
                .sort("_id", 1)
                .limit(BATCH_SIZE)
            )

            # -------------------------------------------------
            # IMPORTANT:
            #
            # If nothing is eligible, DO NOT EXIT.
            #
            # The current database retention worker must
            # continue running forever.
            # -------------------------------------------------

            if not docs:

                print(
                    f"No eligible documents. "
                    f"Sleeping {SLEEP_SECONDS}s..."
                )

                time.sleep(
                    SLEEP_SECONDS
                )

                continue

            # -------------------------------------------------
            # Get last ObjectId in batch
            # -------------------------------------------------

            max_id = docs[-1]["_id"]

            # -------------------------------------------------
            # Delete batch
            # -------------------------------------------------

            result = collection.delete_many(
                {
                    "_id": {
                        "$lte": max_id
                    }
                }
            )

            batch_end = time.perf_counter()

            batch_seconds = (
                batch_end - batch_start
            )

            deleted = result.deleted_count
            metrics.deleted(collection.database.name, deleted)
            record_delete_batch(deleted, batch_seconds)

            total_deleted += deleted

            # -------------------------------------------------
            # Calculate rates
            # -------------------------------------------------

            batch_rate = (
                deleted / batch_seconds
                if batch_seconds > 0
                else 0
            )

            total_seconds = (
                batch_end - script_start
            )

            average_rate = (
                total_deleted / total_seconds
                if total_seconds > 0
                else 0
            )

            # -------------------------------------------------
            # Print workload metrics
            # -------------------------------------------------

            batch_number += 1

            print()
            print(
                f"Batch {batch_number}"
            )

            print(
                f"  Deleted        : "
                f"{deleted}"
            )

            print(
                f"  Batch time     : "
                f"{batch_seconds:.2f}s"
            )

            print(
                f"  Delete rate    : "
                f"{batch_rate:.0f} docs/sec"
            )

            print(
                f"  Total deleted  : "
                f"{total_deleted}"
            )

            print(
                f"  Average rate   : "
                f"{average_rate:.0f} docs/sec"
            )

            print(
                f"  Backlog before : "
                f"{eligible_count}"
            )

            print(
                f"  Retention lag  : "
                f"{retention_lag_days:.2f} days"
            )

            print(
                f"  Max ObjectId   : "
                f"{max_id}"
            )

            # -------------------------------------------------
            # Wait before next retention check
            # -------------------------------------------------

            time.sleep(
                SLEEP_SECONDS
            )

    except KeyboardInterrupt:

        print()
        print(
            "Deletion stopped by user."
        )

        print(
            f"Total deleted: "
            f"{total_deleted}"
        )

    finally:

        client.close()


if __name__ == "__main__":
    main()
