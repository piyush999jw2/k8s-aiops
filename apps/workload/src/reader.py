from pymongo import MongoClient
from datetime import datetime, timezone
import csv
import os
import random
import time

import metrics
from config import (
    MONGO_URI,
    RETAINER_DATABASE,
    COLLECTION_NAME,
)

VEHICLES = 100
QUERIES_PER_SECOND = 40

OUTPUT_FILE = "metrics/query_metrics.csv"


def main():
    client = MongoClient(MONGO_URI)
    collection = client[RETAINER_DATABASE][COLLECTION_NAME]

    print("Connected to MongoDB")
    print(f"Reading from : {RETAINER_DATABASE}.{COLLECTION_NAME}")
    print(f"Queries/sec  : {QUERIES_PER_SECOND}")
    print(f"Output       : {OUTPUT_FILE}")
    print("Press Ctrl+C to stop.\n")

    os.makedirs("metrics", exist_ok=True)

    file_exists = os.path.exists(OUTPUT_FILE)

    with open(OUTPUT_FILE, "a", newline="") as csvfile:

        fieldnames = [
            "timestamp",
            "vehicle_id",
            "latency_ms",
            "documents_returned",
        ]

        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)

        if not file_exists:
            writer.writeheader()

        total_queries = 0
        total_documents = 0
        total_time = 0

        try:
            while True:

                vehicle_id = f"vehicle-{random.randint(0, VEHICLES - 1)}"

                start_time = time.perf_counter()

                cursor = collection.find(
                    {"vehicleId": vehicle_id}
                ).limit(10)

                documents = list(cursor)

                elapsed = time.perf_counter() - start_time
                metrics.query_latency(elapsed)

                latency_ms = elapsed * 1000

                total_queries += 1
                total_documents += len(documents)
                total_time += elapsed

                timestamp = datetime.now(timezone.utc).isoformat()

                writer.writerow({
                    "timestamp": timestamp,
                    "vehicle_id": vehicle_id,
                    "latency_ms": round(latency_ms, 3),
                    "documents_returned": len(documents),
                })

                csvfile.flush()

                print(
                    f"Query {total_queries} | "
                    f"Vehicle: {vehicle_id} | "
                    f"Docs: {len(documents)} | "
                    f"Latency: {latency_ms:.2f} ms"
                )

                time.sleep(1 / QUERIES_PER_SECOND)

        except KeyboardInterrupt:

            print("\nReader stopped.")

            if total_queries > 0:

                avg_latency = (
                    total_time / total_queries
                ) * 1000

                print(f"Total queries   : {total_queries}")
                print(f"Documents read  : {total_documents}")
                print(
                    f"Average latency : "
                    f"{avg_latency:.2f} ms"
                )

        finally:
            client.close()


if __name__ == "__main__":
    main()
