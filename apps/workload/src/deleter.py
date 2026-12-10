from pymongo import MongoClient
from bson import ObjectId
from datetime import datetime, timezone, timedelta
import time
import csv
import os

import metrics
from config import (
    MONGO_URI,
    RETAINER_DATABASE,
    COLLECTION_NAME,
)


# ============================================================
# Configuration
# ============================================================

RETENTION_DAYS = 59
RETENTION_SECONDS = int(os.getenv("RETENTION_SECONDS", RETENTION_DAYS * 86400))
BATCH_SIZE = int(os.getenv("BATCH_SIZE", 150000))
SLEEP_SECONDS = 1

RETENTION_METRICS_FILE = "metrics/retention_metrics.csv"


# ============================================================
# Helper functions
# ============================================================

def get_cutoff():
    """
    Calculate the retention cutoff timestamp.
    """

    return datetime.now(timezone.utc) - timedelta(
        seconds=RETENTION_SECONDS
    )


def get_cutoff_object_id(cutoff):
    """
    Convert a datetime into the corresponding MongoDB ObjectId.
    """

    return ObjectId.from_datetime(cutoff)


def get_retention_state(collection):
    """
    Calculate the current retention backlog and lag.

    Returns:
        cutoff
        backlog
        oldest_eligible_timestamp
        retention_lag_days
    """

    cutoff = get_cutoff()

    cutoff_id = get_cutoff_object_id(cutoff)

    backlog = collection.count_documents(
        {
            "_id": {
                "$lt": cutoff_id
            }
        }
    )

    if backlog == 0:
        return (
            cutoff,
            0,
            None,
            0.0
        )

    cursor = (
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
        .limit(1)
    )

    oldest = next(cursor, None)

    if oldest is None:
        return (
            cutoff,
            0,
            None,
            0.0
        )

    oldest_timestamp = oldest["_id"].generation_time

    retention_lag_days = (
        cutoff - oldest_timestamp
    ).total_seconds() / 86400

    return (
        cutoff,
        backlog,
        oldest_timestamp,
        retention_lag_days
    )


def initialize_metrics_file():
    """
    Create the retention metrics CSV and write the header
    if the file does not already exist.
    """

    directory = os.path.dirname(RETENTION_METRICS_FILE)

    if directory:
        os.makedirs(directory, exist_ok=True)

    file_exists = os.path.exists(
        RETENTION_METRICS_FILE
    )

    if not file_exists or os.path.getsize(
        RETENTION_METRICS_FILE
    ) == 0:

        with open(
            RETENTION_METRICS_FILE,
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


DELETE_METRICS_FILE = "metrics/retention_deletes.csv"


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
    backlog,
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
        RETENTION_METRICS_FILE,
        "a",
        newline=""
    ) as file:

        writer = csv.writer(file)

        writer.writerow([
            timestamp.isoformat(),
            cutoff.isoformat(),
            backlog,
            oldest_timestamp.isoformat()
            if oldest_timestamp
            else "",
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
        RETAINER_DATABASE
    ][
        COLLECTION_NAME
    ]

    print("============================================================")
    print("MongoDB Continuous Retention Worker")
    print("============================================================")
    print(f"Database       : {RETAINER_DATABASE}")
    print(f"Collection     : {COLLECTION_NAME}")
    print(f"Retention      : {RETENTION_DAYS} days")
    print(f"Batch size     : {BATCH_SIZE}")
    print(f"Sleep interval : {SLEEP_SECONDS}s")
    print(f"Metrics file   : {RETENTION_METRICS_FILE}")
    print("Mode           : CONTINUOUS")
    print("============================================================")
    print()

    total_deleted = 0
    script_start = time.time()
    batch_number = 0

    try:

        while True:

            batch_number += 1

            # ------------------------------------------------
            # Check retention state
            # ------------------------------------------------

            (
                cutoff,
                backlog_before,
                oldest_timestamp,
                retention_lag_days
            ) = get_retention_state(collection)

            # ------------------------------------------------
            # Record retention state
            # ------------------------------------------------

            record_retention_metrics(
                cutoff,
                backlog_before,
                oldest_timestamp,
                retention_lag_days
            )

            # ------------------------------------------------
            # Print retention state
            # ------------------------------------------------

            print()
            print(
                f"Retention cutoff: "
                f"{cutoff.isoformat()}"
            )

            print(
                f"Eligible backlog : "
                f"{backlog_before}"
            )

            if oldest_timestamp:

                print(
                    f"Oldest eligible : "
                    f"{oldest_timestamp.isoformat()}"
                )

            print(
                f"Retention lag   : "
                f"{retention_lag_days:.4f} days"
            )

            # ------------------------------------------------
            # No eligible documents
            # ------------------------------------------------

            if backlog_before == 0:

                print(
                    f"No eligible documents. "
                    f"Sleeping {SLEEP_SECONDS}s..."
                )

                time.sleep(
                    SLEEP_SECONDS
                )

                continue

            # ------------------------------------------------
            # Calculate cutoff ObjectId
            # ------------------------------------------------

            cutoff_id = get_cutoff_object_id(
                cutoff
            )

            # ------------------------------------------------
            # Fetch one batch of eligible documents
            # ------------------------------------------------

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

            if not docs:

                time.sleep(
                    SLEEP_SECONDS
                )

                continue

            # ------------------------------------------------
            # Get last ObjectId
            # ------------------------------------------------

            max_id = docs[-1]["_id"]

            # ------------------------------------------------
            # Delete batch
            # ------------------------------------------------

            batch_start = time.time()

            result = collection.delete_many(
                {
                    "_id": {
                        "$lte": max_id
                    }
                }
            )

            batch_time = (
                time.time() -
                batch_start
            )

            deleted = result.deleted_count
            metrics.deleted(collection.database.name, deleted)
            record_delete_batch(deleted, batch_time)

            total_deleted += deleted

            # ------------------------------------------------
            # Calculate rates
            # ------------------------------------------------

            if batch_time > 0:

                batch_rate = (
                    deleted /
                    batch_time
                )

            else:

                batch_rate = 0

            total_time = (
                time.time() -
                script_start
            )

            if total_time > 0:

                average_rate = (
                    total_deleted /
                    total_time
                )

            else:

                average_rate = 0

            # ------------------------------------------------
            # Print results
            # ------------------------------------------------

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
                f"{batch_time:.2f}s"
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
                f"{backlog_before}"
            )

            print(
                f"  Retention lag  : "
                f"{retention_lag_days:.4f} days"
            )

            print(
                f"  Max ObjectId   : "
                f"{max_id}"
            )

            # ------------------------------------------------
            # Wait before next retention check
            # ------------------------------------------------

            time.sleep(
                SLEEP_SECONDS
            )

    except KeyboardInterrupt:

        print()
        print("============================================================")
        print("Retention worker stopped.")
        print(f"Total deleted: {total_deleted}")
        print("============================================================")

    finally:

        client.close()


if __name__ == "__main__":
    main()
