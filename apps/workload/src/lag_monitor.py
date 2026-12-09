"""Independent retention-lag monitor: samples the oldest document of each collection.

Env vars: CURRENT_RETENTION_SECONDS (default 600), RETAINER_RETENTION_SECONDS (default 1800),
          INTERVAL_SECONDS (default 10)
"""
import csv, os, time
from datetime import datetime, timezone, timedelta
from pymongo import MongoClient
from config import MONGO_URI, CURRENT_DATABASE, RETAINER_DATABASE, COLLECTION_NAME

TARGETS = [(CURRENT_DATABASE, int(os.getenv("CURRENT_RETENTION_SECONDS", 600))),
           (RETAINER_DATABASE, int(os.getenv("RETAINER_RETENTION_SECONDS", 1800)))]
INTERVAL = float(os.getenv("INTERVAL_SECONDS", 10))
OUT = "metrics/lag_monitor.csv"

def main():
    client = MongoClient(MONGO_URI)
    os.makedirs("metrics", exist_ok=True)
    new = not os.path.exists(OUT)
    f = open(OUT, "a", newline=""); w = csv.writer(f)
    if new:
        w.writerow(["timestamp", "database", "retention_seconds", "oldest_timestamp",
                    "lag_seconds", "docs_estimated", "probe_ms"])
    print(f"lag monitor every {INTERVAL}s: {TARGETS}", flush=True)
    try:
        while True:
            start = time.time()
            for db, ret in TARGETS:
                c = client[db][COLLECTION_NAME]
                t0 = time.time()
                doc = c.find_one({}, {"_id": 1}, sort=[("_id", 1)])
                docs = c.estimated_document_count()
                probe = (time.time() - t0) * 1000
                now = datetime.now(timezone.utc)
                cutoff = now - timedelta(seconds=ret)
                oldest = doc["_id"].generation_time if doc else None
                lag = max(0.0, (cutoff - oldest).total_seconds()) if oldest else 0.0
                w.writerow([now.isoformat(), db, ret, oldest.isoformat() if oldest else "",
                            f"{lag:.1f}", docs, f"{probe:.1f}"])
            f.flush()
            time.sleep(max(0, INTERVAL - (time.time() - start)))
    except KeyboardInterrupt:
        print("lag monitor stopped", flush=True)
    finally:
        f.close(); client.close()

if __name__ == "__main__":
    main()
