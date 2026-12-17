"""Build the 19 model features from Prometheus, exactly like build_dataset.py / train_final.py."""
import math
import os
import statistics

import pandas as pd
import requests

PROM_URL = os.getenv("PROM_URL", "http://monitoring-kube-prometheus-prometheus.monitoring.svc:9090")
MONGO_NS = os.getenv("MONGO_NAMESPACE", "mongodb")
MONGO_POD = os.getenv("MONGO_POD", "mongodb-0")
MONGO_CONTAINER = os.getenv("MONGO_CONTAINER", "mongodb")
DISK_DEVICE = os.getenv("DISK_DEVICE", "sdb")
IOPS_LIMIT = float(os.getenv("IOPS_LIMIT", "500"))
QUERY_BASELINE_MS = os.getenv("QUERY_BASELINE_MS")    # optional fixed baseline for query_p95_ratio
WIN_S = 30                                            # one row = one 30-second window
KEEP = 40                                             # rows kept in memory (20 minutes)
DATABASES = ("current", "retainer")

# same names, same order as FEATS in train_final.py
FEATS = ["cpu_pct", "load_per_cpu", "w_iops_ratio", "r_iops_ratio", "w_iops_ratio_max_2m", "dirty_ratio",
         "dirty_ratio_slope_2m", "lock_queue", "delete_balance_2m", "delete_balance_5m", "w_iops_ratio_slope_5m",
         "dirty_ratio_slope_5m", "query_p95_ratio_slope_5m", "load_per_cpu_slope_5m", "cpu_pct_slope_5m",
         "query_p95_ratio", "lag_ratio", "lag_ratio_slope_2m", "backlog_growth_2m"]
NAN = float("nan")


# ---------- Prometheus helpers ----------
def query(expr):
    r = requests.get(f"{PROM_URL}/api/v1/query", params={"query": expr}, timeout=10)
    r.raise_for_status()
    return r.json()["data"]["result"]


def scalar(expr):
    res = query(expr)
    return float(res[0]["value"][1]) if res else NAN


def by_label(expr, label):
    return {x["metric"].get(label): float(x["value"][1]) for x in query(expr)}


def div(a, b):
    try:
        return a / b if b and not math.isnan(b) else NAN
    except TypeError:
        return NAN


def mongo_node():
    res = query(f'kube_pod_info{{namespace="{MONGO_NS}",pod="{MONGO_POD}"}}')
    return res[0]["metric"].get("node") if res else "unknown"


# ---------- step 1: raw numbers for one 30-second window ----------
def sample():
    node = mongo_node()
    on_node = f'* on(instance) group_left(nodename) node_uname_info{{nodename="{node}"}}'
    sel = f'namespace="{MONGO_NS}",pod="{MONGO_POD}",container="{MONGO_CONTAINER}"'
    system = {
        "cpu_used": scalar(f'sum(rate(container_cpu_usage_seconds_total{{{sel}}}[1m]))'),
        "cpu_limit": scalar(f'sum(kube_pod_container_resource_limits{{{sel},resource="cpu"}})'),
        "load1": scalar(f'max(node_load1 {on_node})'),
        "w_iops": scalar(f'max(rate(node_disk_writes_completed_total{{device="{DISK_DEVICE}"}}[1m]) {on_node})'),
        "r_iops": scalar(f'max(rate(node_disk_reads_completed_total{{device="{DISK_DEVICE}"}}[1m]) {on_node})'),
        "dirty": scalar('max(mongodb_ss_wt_cache_tracked_dirty_bytes_in_the_cache)'),
        "cache_max": scalar('max(mongodb_ss_wt_cache_maximum_bytes_configured)'),
        "lock_queue": scalar('max(mongodb_ss_globalLock_currentQueue{count_type="total"})'),
        "p95_ms": 1000 * scalar('histogram_quantile(0.95, sum by (le) '
                                '(rate(workload_query_latency_seconds_bucket[1m])))'),
    }
    per_db = {
        "insert_rate": by_label('sum by (database) (rate(workload_documents_inserted_total[2m]))', "database"),
        "delete_rate_2m": by_label('sum by (database) (rate(workload_documents_deleted_total[2m]))', "database"),
        "lag_seconds": by_label('max by (database) (retention_lag_seconds)', "database"),
        "retention_s": by_label('max by (database) (retention_period_seconds)', "database"),
        "docs": by_label('max by (database) (retention_documents_estimated)', "database"),
    }
    return system, per_db


# ---------- step 2: base features (one row) ----------
def base_row(system, per_db, db, qbase):
    lag = per_db["lag_seconds"].get(db, NAN)
    return {
        "cpu_pct": 100 * div(system["cpu_used"], system["cpu_limit"]),   # 0-100 scale, like training
        "load_per_cpu": div(system["load1"], system["cpu_limit"]),
        "w_iops_ratio": div(system["w_iops"], IOPS_LIMIT),
        "r_iops_ratio": div(system["r_iops"], IOPS_LIMIT),
        "dirty_ratio": div(system["dirty"], system["cache_max"]),
        "lock_queue": system["lock_queue"],
        "insert_rate": per_db["insert_rate"].get(db, 0.0),
        "delete_rate_2m": per_db["delete_rate_2m"].get(db, 0.0),
        "query_p95_ratio": div(system["p95_ms"], qbase) if qbase else NAN,
        "lag_seconds": lag,
        "retention_s": per_db["retention_s"].get(db, NAN),
        "lag_ratio": div(lag, per_db["retention_s"].get(db, NAN)),
        "docs": per_db["docs"].get(db, NAN),
    }


# ---------- step 4: derived features, same formulas as training ----------
def derive(f):
    f = f.copy()
    f["w_iops_ratio_max_2m"] = f["w_iops_ratio"].rolling(4, min_periods=1).max()
    f["dirty_ratio_slope_2m"] = f["dirty_ratio"].diff(4)
    f["lag_ratio_slope_2m"] = f["lag_ratio"].diff(4)
    f["backlog_growth_2m"] = f["docs"].diff(4) / (f["insert_rate"] * 4 * WIN_S + 1)
    ins5 = f["insert_rate"].rolling(10, min_periods=1).mean()
    del5 = f["delete_rate_2m"].rolling(10, min_periods=1).mean()
    f["delete_balance_2m"] = (f["delete_rate_2m"] - f["insert_rate"]) / (f["delete_rate_2m"] + f["insert_rate"] + 1)
    f["delete_balance_5m"] = (del5 - ins5) / (del5 + ins5 + 1)
    for c in ["w_iops_ratio", "dirty_ratio", "query_p95_ratio", "load_per_cpu", "cpu_pct"]:
        f[c + "_slope_5m"] = f[c].rolling(2, min_periods=1).mean().diff(10)
    return f


# ---------- the builder the predictor uses ----------
class FeatureBuilder:
    def __init__(self):
        self.rows = {db: [] for db in DATABASES}
        self.p95_seen = []
        self.qbase = float(QUERY_BASELINE_MS) if QUERY_BASELINE_MS else None

    def warmed_up(self):
        return min(len(r) for r in self.rows.values()) >= 12     # 6 minutes: enough for the 5-minute slopes

    def update(self):
        system, per_db = sample()
        if self.qbase is None and not math.isnan(system["p95_ms"]):
            self.p95_seen.append(system["p95_ms"])
            if len(self.p95_seen) >= 10:                          # like training: median of first 10 windows
                self.qbase = max(statistics.median(self.p95_seen), 0.5)
        features, latest = {}, {}
        for db in DATABASES:
            self.rows[db] = (self.rows[db] + [base_row(system, per_db, db, self.qbase)])[-KEEP:]
            frame = derive(pd.DataFrame(self.rows[db]))
            features[db] = frame[FEATS].iloc[[-1]]                # 1-row table, model's column order
            latest[db] = frame.iloc[-1].to_dict()
        return features, latest
