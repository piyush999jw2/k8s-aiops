"""Live lag predictor: features -> model risk -> alarm + three-layer verdict -> Prometheus metrics."""
import math
import os
import time

import joblib
from prometheus_client import Counter, Gauge, start_http_server

import features as F

MODEL_PATH = os.getenv("MODEL_PATH", "/app/model/warning_model.joblib")
INTERVAL = float(os.getenv("INTERVAL_SECONDS", "30"))
METRICS_PORT = int(os.getenv("METRICS_PORT", "8000"))
OFF_TH, HOLD_MIN, CALM_MIN = 0.40, 5, 3          # alarm hysteresis, same as the lab's predict.py
VERDICTS = {"OK": 0, "WATCH": 1, "WARNING": 2, "CRITICAL": 3}

# ---------- metrics ----------
RISK = Gauge("aiops_lag_risk", "Model probability that lag exceeds 10% within 10 minutes", ["database"])
ALARM = Gauge("aiops_lag_alarm", "1 while the early-warning alarm is on (with hysteresis)", ["database"])
VERDICT = Gauge("aiops_lag_verdict", "0=OK 1=WATCH 2=WARNING 3=CRITICAL", ["database"])
COVERAGE = Gauge("aiops_delete_coverage", "Deletes / documents due for deletion (15-minute window)", ["database"])
FORECAST = Gauge("aiops_minutes_to_warning", "Forecast minutes until lag reaches 10% (-1 = not growing)", ["database"])
RULE = Gauge("aiops_resource_rule", "1 if IOPS > 90% of limit or (CPU > 95% and dirty > 18%)")
FEATURE = Gauge("aiops_feature", "Current value of each model feature", ["database", "feature"])
WARMED = Gauge("aiops_predictor_warmed_up", "1 once enough history exists for all features")
UP = Gauge("aiops_predictor_up", "1 if the last cycle succeeded")
ERRORS = Counter("aiops_predictor_errors_total", "Failed prediction cycles")


def load_model():
    bundle = joblib.load(MODEL_PATH)
    assert list(bundle["features"]) == F.FEATS, "model features do not match features.py"
    print(f"model loaded: threshold={bundle['threshold']} trained_on={len(bundle['trained_on'])} runs", flush=True)
    return bundle


def coverage(db, retention_s):
    """Layer 1: deletes over the last 15 min / inserts that became due (inserted one retention ago)."""
    if not retention_s or math.isnan(retention_s):
        return F.NAN
    off = int(retention_s)
    deleted = F.scalar(f'sum(rate(workload_documents_deleted_total{{database="{db}"}}[15m]))')
    due = F.scalar(f'sum(rate(workload_documents_inserted_total{{database="{db}"}}[15m] offset {off}s))')
    return F.div(deleted, due) if due and due > 1 else F.NAN


class Alarm:
    """Turns on at risk >= threshold; turns off only after HOLD_MIN on and CALM_MIN below OFF_TH."""
    def __init__(self, threshold):
        self.threshold, self.on, self.on_since, self.calm_since = threshold, False, 0.0, None

    def update(self, risk, now):
        if not self.on and risk >= self.threshold:
            self.on, self.on_since, self.calm_since = True, now, None
        elif self.on:
            self.calm_since = (self.calm_since or now) if risk < OFF_TH else None
            if (now - self.on_since >= HOLD_MIN * 60 and self.calm_since
                    and now - self.calm_since >= CALM_MIN * 60):
                self.on = False
        return self.on


def verdict(lag_ratio, lag_slope, cov, rule_on, alarm_on, warn):
    if lag_ratio >= warn and lag_slope > 0:
        return "CRITICAL"
    if lag_ratio >= warn or (not math.isnan(cov) and cov < 0.95) or rule_on:
        return "WARNING"
    if alarm_on:
        return "WATCH"
    return "OK"


def main():
    bundle = load_model()
    model, threshold, warn, healthy = bundle["model"], bundle["threshold"], bundle["warn"], bundle["healthy"]
    builder = F.FeatureBuilder()
    alarms = {db: Alarm(threshold) for db in F.DATABASES}
    start_http_server(METRICS_PORT)
    print(f"predictor every {INTERVAL}s, metrics on :{METRICS_PORT}", flush=True)

    while True:
        start = time.time()
        try:
            feats, latest = builder.update()
            WARMED.set(1 if builder.warmed_up() else 0)
            any_row = latest[F.DATABASES[0]]
            rule_on = (any_row["w_iops_ratio"] > 0.90
                       or (any_row["cpu_pct"] > 95 and any_row["dirty_ratio"] > 0.18))
            RULE.set(1 if rule_on else 0)

            for db in F.DATABASES:
                row = latest[db]
                risk = float(model.predict_proba(feats[db])[0, 1])
                lag = row["lag_ratio"] if not math.isnan(row["lag_ratio"]) else 0.0
                slope = row["lag_ratio_slope_2m"] if not math.isnan(row["lag_ratio_slope_2m"]) else 0.0
                # layer 3: the model only judges healthy moments (as in training)
                alarm_on = alarms[db].update(risk, start) if lag < healthy else alarms[db].on

                ret = row["retention_s"]
                cov = coverage(db, ret)
                growth = 1 - cov if not math.isnan(cov) else F.NAN
                minutes = (((warn * ret) - row["lag_seconds"]) / growth / 60
                           if not math.isnan(growth) and growth > 0.01 and lag < warn else -1)
                v = verdict(lag, slope, cov, rule_on, alarm_on, warn)

                RISK.labels(database=db).set(risk)
                ALARM.labels(database=db).set(1 if alarm_on else 0)
                VERDICT.labels(database=db).set(VERDICTS[v])
                COVERAGE.labels(database=db).set(cov)
                FORECAST.labels(database=db).set(minutes)
                for name in F.FEATS:
                    FEATURE.labels(database=db, feature=name).set(float(feats[db][name].iloc[0]))

                print(f"{db:9s} risk={risk:.2f} alarm={int(alarm_on)} lag={lag:.3f} "
                      f"coverage={cov:.2f} verdict={v}", flush=True)
            UP.set(1)
        except Exception as e:
            UP.set(0)
            ERRORS.inc()
            print(f"cycle failed: {type(e).__name__}: {e}", flush=True)
        time.sleep(max(0, INTERVAL - (time.time() - start)))


if __name__ == "__main__":
    main()
