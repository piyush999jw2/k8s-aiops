from pymongo import MongoClient
from bson import ObjectId
from datetime import datetime, timezone, timedelta
import time
import secrets
import os

from config import (
    MONGO_URI,
    CURRENT_DATABASE,
    RETAINER_DATABASE,
    COLLECTION_NAME,
    DOCUMENTS_PER_BATCH,
    SLEEP_SECONDS,
)

HISTORICAL_DAYS = 70

# ============================================================
# Writer identity
# ============================================================

WRITER_ID = os.getenv("WRITER_ID", "writer-1")

try:
    WRITER_NUMBER = int(
        WRITER_ID.split("-")[-1]
    )
except ValueError:
    WRITER_NUMBER = 1

# Each writer gets its own 5-byte process identifier.
# This remains constant for the lifetime of this process.
PROCESS_RANDOM = secrets.token_bytes(5)


# ============================================================
# ObjectId generation
# ============================================================

def create_historical_object_id(
    timestamp,
    counter
):
    """
    Create a historical ObjectId:

        4 bytes = timestamp
        5 bytes = writer/process identifier
        3 bytes = counter

    This keeps ObjectIds unique across concurrent writers
    while preserving the historical timestamp.
    """

    timestamp_bytes = int(
        timestamp.timestamp()
    ).to_bytes(
        4,
        byteorder="big"
    )

    counter_bytes = counter.to_bytes(
        3,
        byteorder="big"
    )

    return ObjectId(
        timestamp_bytes +
        PROCESS_RANDOM +
        counter_bytes
    )


# ============================================================
# Document generation
# ============================================================

def create_document(
    sequence,
    historical_timestamp,
    counter
):

    return {
        "_id": create_historical_object_id(
            historical_timestamp,
            counter
        ),

        "vehicleId": (
            f"vehicle-{sequence % 100}"
        ),

        "timestamp": historical_timestamp,

        "latitude": 19.0760,

        "longitude": 72.8777,

        "speed": sequence % 120,

        "temperature": (
            20 + (sequence % 20)
        ),

        "sequence": sequence,

        "writerId": WRITER_ID,
    }


# ============================================================
# Main
# ============================================================

def main():

    client = MongoClient(
        MONGO_URI
    )

    current_collection = client[
        CURRENT_DATABASE
    ][
        COLLECTION_NAME
    ]

    retainer_collection = client[
        RETAINER_DATABASE
    ][
        COLLECTION_NAME
    ]

    print("Connected to MongoDB")
    print(
        f"Writer ID : {WRITER_ID}"
    )
    print(
        f"Current   : "
        f"{CURRENT_DATABASE}.{COLLECTION_NAME}"
    )
    print(
        f"Retainer  : "
        f"{RETAINER_DATABASE}.{COLLECTION_NAME}"
    )
    print(
        "Mode      : CONTINUOUS WRITER"
    )
    print()

    total_inserted = 0

    # Start counter at a random point so a process restart
    # is even less likely to reuse the same ObjectId space.
    object_id_counter = (
        secrets.randbelow(0x1000000)
    )

    try:

        while True:

            documents = []

            start_date = (
                datetime.now(timezone.utc)
                - timedelta(
                    days=HISTORICAL_DAYS
                )
            )

            total_documents = (
                DOCUMENTS_PER_BATCH
            )

            total_seconds = (
                HISTORICAL_DAYS *
                24 *
                60 *
                60
            )

            seconds_per_document = (
                total_seconds /
                total_documents
            )

            for i in range(
                DOCUMENTS_PER_BATCH
            ):

                sequence = (
                    WRITER_NUMBER *
                    1_000_000_000 +
                    total_inserted +
                    i
                )

                historical_timestamp = (
                    start_date +
                    timedelta(
                        seconds=(
                            i *
                            seconds_per_document
                        )
                    )
                )

                document = create_document(
                    sequence,
                    historical_timestamp,
                    object_id_counter
                )

                documents.append(
                    document
                )

                object_id_counter += 1

                object_id_counter %= (
                    0x1000000
                )

            start = time.time()

            current_documents = [
                document.copy()
                for document in documents
            ]

            retainer_documents = [
                document.copy()
                for document in documents
            ]

            current_result = (
                current_collection.insert_many(
                    current_documents,
                    ordered=False
                )
            )

            retainer_result = (
                retainer_collection.insert_many(
                    retainer_documents,
                    ordered=False
                )
            )

            elapsed = (
                time.time() -
                start
            )

            inserted = len(
                current_result.inserted_ids
            )

            total_inserted += inserted

            rate = (
                inserted / elapsed
                if elapsed > 0
                else 0
            )

            print(
                f"Batch | "
                f"Writer: {WRITER_ID} | "
                f"Current: "
                f"{len(current_result.inserted_ids)} | "
                f"Retainer: "
                f"{len(retainer_result.inserted_ids)} | "
                f"Time: {elapsed:.2f}s | "
                f"Rate: {rate:.0f} docs/sec | "
                f"Total: {total_inserted}"
            )

            time.sleep(
                SLEEP_SECONDS
            )

    except KeyboardInterrupt:

        print(
            f"\nWriter {WRITER_ID} stopped."
        )

    finally:

        client.close()


if __name__ == "__main__":
    main()
