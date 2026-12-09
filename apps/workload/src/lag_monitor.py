"""Independent retention-lag monitor with Prometheus metrics on :METRICS_PORT/metrics."""
import csv, os, time
from datetime import datetime, timezone, timedelta
from pymongo import MongoClient
from prometheus_client import Counter, Gauge, start_http_server
from config import MONGO_URI, CURRENT_DATABASE, RETAINER_DATABASE, COLLECTION_NAME

TARGETS = [(CURRENT_DATABASE, int(os.getenv("CURRENT_RETENTION_SECONDS", 600))),
           (RETAINER_DATABASE, int(os.getenv("RETAINER_RETENTION_SECONDS", 1800)))]
INTERVAL = float(os.getenv("INTERVAL_SECONDS", 10))
METRICS_PORT = int(os.getenv("METRICS_PORT", 8000))
WRITE_CSV = os.getenv("WRITE_CSV", "1") == "1"
OUT = "metrics/lag_monitor.csv"

LAG = Gauge("retention_lag_seconds", "Seconds the oldest document is past the retention cutoff", ["database"])
LAG_RATIO = Gauge("retention_lag_ratio", "Retention lag divided by the retention period", ["database"])
RETENTION = Gauge("retention_period_seconds", "Configured retention period", ["database"])
OLDEST_AGE = Gauge("retention_oldest_age_seconds", "Age of the oldest document", ["database"])
DOCS = Gauge("retention_documents_estimated", "Estimated document count of the collection", ["database"])
PROBE = Gauge("retention_probe_seconds", "Time taken to sample the collection", ["database"])
UP = Gauge("retention_monitor_up", "1 if the last sample succeeded, 0 if it failed")
ERRORS = Counter("retention_monitor_errors_total", "Number of failed samples")
LAST_RUN = Gauge("retention_monitor_last_run_timestamp_seconds", "Unix time of the last successful sample")


def sample(client, w):
    for db, ret in TARGETS:
        c = client[db][COLLECTION_NAME]
        t0 = time.time()
        doc = c.find_one({}, {"_id": 1}, sort=[("_id", 1)])
        docs = c.estimated_document_count()
        probe = time.time() - t0
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(seconds=ret)
        oldest = doc["_id"].generation_time if doc else None
        lag = max(0.0, (cutoff - oldest).total_seconds()) if oldest else 0.0
        age = (now - oldest).total_seconds() if oldest else 0.0

        LAG.labels(database=db).set(lag)
        LAG_RATIO.labels(database=db).set(lag / ret if ret else 0.0)
        OLDEST_AGE.labels(database=db).set(age)
        DOCS.labels(database=db).set(docs)
        PROBE.labels(database=db).set(probe)

        if w:
            w.writerow([now.isoformat(), db, ret, oldest.isoformat() if oldest else "",
                        f"{lag:.1f}", docs, f"{probe * 1000:.1f}"])


def main():
    start_http_server(METRICS_PORT)
    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)

    f = w = None
    if WRITE_CSV:
        os.makedirs("metrics", exist_ok=True)
        new = not os.path.exists(OUT)
        f = open(OUT, "a", newline=""); w = csv.writer(f)
        if new:
            w.writerow(["timestamp", "database", "retention_seconds", "oldest_timestamp",
                        "lag_seconds", "docs_estimated", "probe_ms"])

    for db, ret in TARGETS:
        RETENTION.labels(database=db).set(ret)

    print(f"lag monitor every {INTERVAL}s: {TARGETS}, metrics on :{METRICS_PORT}", flush=True)
    try:
        while True:
            start = time.time()
            try:
                sample(client, w)
                if f:
                    f.flush()
                UP.set(1)
                LAST_RUN.set_to_current_time()
            except Exception as e:
                UP.set(0)
                ERRORS.inc()
                print(f"sample failed: {type(e).__name__}: {e}", flush=True)
            time.sleep(max(0, INTERVAL - (time.time() - start)))
    except KeyboardInterrupt:
        print("lag monitor stopped", flush=True)
    finally:
        if f:
            f.close()
        client.close()


if __name__ == "__main__":
    main()
