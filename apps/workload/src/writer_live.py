"""Live telemetry writer: current timestamps, controlled rate, load phases.

Env vars:
  WRITER_ID   e.g. writer-1
  SCHEDULE    "minutes:docs_per_sec,..." e.g. "20:100,30:200,30:400,30:700,30:100"
"""
import csv, os, random, time
from datetime import datetime, timezone
from bson import ObjectId
from pymongo import MongoClient
import metrics
from config import MONGO_URI, CURRENT_DATABASE, RETAINER_DATABASE, COLLECTION_NAME

WRITER_ID = os.getenv("WRITER_ID", "writer-1")
SCHEDULE = os.getenv("SCHEDULE", "20:100,30:200,30:400,30:700,30:100")
VEHICLES = 100
TICK = 1.0  # seconds per insert chunk
METRICS_FILE = f"metrics/writer_metrics_{WRITER_ID}.csv"


def parse_schedule(text):
    phases = []
    for i, part in enumerate(text.split(",")):
        minutes, rate = part.split(":")
        phases.append((i + 1, float(minutes), int(rate)))
    return phases


def make_document(seq, now):
    return {
        "_id": ObjectId(),                      # timestamp = now
        "vehicleId": f"vehicle-{random.randrange(VEHICLES)}",
        "timestamp": now,
        "latitude": round(19.0760 + random.uniform(-0.05, 0.05), 6),
        "longitude": round(72.8777 + random.uniform(-0.05, 0.05), 6),
        "speed": random.randint(0, 120),
        "temperature": random.randint(20, 40),
        "sequence": seq,
        "writerId": WRITER_ID,
    }


def main():
    client = MongoClient(MONGO_URI)
    cur = client[CURRENT_DATABASE][COLLECTION_NAME]
    ret = client[RETAINER_DATABASE][COLLECTION_NAME]
    phases = parse_schedule(SCHEDULE)
    os.makedirs("metrics", exist_ok=True)
    new = not os.path.exists(METRICS_FILE)
    f = open(METRICS_FILE, "a", newline="")
    w = csv.writer(f)
    if new:
        w.writerow(["timestamp", "writer_id", "phase", "target_rate", "inserted",
                    "insert_duration_s", "achieved_rate"])
    print(f"{WRITER_ID} live writer, schedule {SCHEDULE}", flush=True)
    seq = 0
    try:
        for phase, minutes, rate in phases:
            end = time.time() + minutes * 60
            print(f"{WRITER_ID} phase {phase}: {rate} docs/s for {minutes} min", flush=True)
            while time.time() < end:
                tick_start = time.time()
                now = datetime.now(timezone.utc)
                docs = [make_document(seq + i, now) for i in range(rate)]
                seq += rate
                t0 = time.time()
                if docs:
                    cur.insert_many([d.copy() for d in docs], ordered=False)
                    ret.insert_many([d.copy() for d in docs], ordered=False)
                    metrics.inserted(cur.database.name, len(docs)); metrics.inserted(ret.database.name, len(docs))
                dur = time.time() - t0
                elapsed = time.time() - tick_start
                achieved = len(docs) / max(elapsed, TICK)
                w.writerow([now.isoformat(), WRITER_ID, phase, rate, len(docs),
                            f"{dur:.3f}", f"{achieved:.1f}"])
                f.flush()
                if elapsed < TICK:
                    time.sleep(TICK - elapsed)
    except KeyboardInterrupt:
        print(f"{WRITER_ID} stopped", flush=True)
    finally:
        f.close()
        client.close()
        print(f"{WRITER_ID} finished, {seq} documents", flush=True)


if __name__ == "__main__":
    main()
