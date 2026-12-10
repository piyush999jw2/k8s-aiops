"""Shared Prometheus metrics for the workload scripts.

The metrics server starts automatically on first use (port METRICS_PORT, default 8000).
"""
import os
from prometheus_client import Counter, Histogram, start_http_server

DOCS_INSERTED = Counter("workload_documents_inserted_total",
                        "Documents inserted by the writer", ["database"])
DOCS_DELETED = Counter("workload_documents_deleted_total",
                       "Documents removed by the retention deleters", ["database"])
QUERY_LATENCY = Histogram("workload_query_latency_seconds",
                          "Latency of reader queries",
                          buckets=(0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1,
                                   0.25, 0.5, 1, 2.5, 5, 10))

_started = False


def _ensure_started():
    global _started
    if not _started:
        start_http_server(int(os.getenv("METRICS_PORT", "8000")))
        _started = True


def inserted(database, count):
    _ensure_started()
    DOCS_INSERTED.labels(database=database).inc(count)


def deleted(database, count):
    _ensure_started()
    DOCS_DELETED.labels(database=database).inc(count)


def query_latency(seconds):
    _ensure_started()
    QUERY_LATENCY.observe(seconds)
