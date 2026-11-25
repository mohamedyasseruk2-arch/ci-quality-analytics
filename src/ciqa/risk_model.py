"""Predict which CI runs are likely to fail, using only information known before the run starts.

Trains on the earlier 80% of runs and evaluates on the most recent 20% (a time-based split,
so the model is always predicting the future). Compares against a simple baseline: the
workflow's own failure rate over the previous 7 days.
"""
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

CATEGORICAL = ["workflow_id", "trigger_type", "prev_result_same_branch"]
NUMERIC = ["wf_fail_rate_7d", "wf_runs_24h", "hour_of_day", "day_of_week"]


def time_split(df, test_share=0.2):
    df = df.sort_values("created_at").reset_index(drop=True)
    cut = int(len(df) * (1 - test_share))
    return df.iloc[:cut], df.iloc[cut:]


def build_model():
    pre = ColumnTransformer([
        ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), CATEGORICAL),
        ("num", "passthrough", NUMERIC),
    ])
    return Pipeline([("pre", pre), ("clf", HistGradientBoostingClassifier(
        max_iter=200, learning_rate=0.05, class_weight="balanced", random_state=42))])


def precision_at_top(y_true, scores, share=0.1):
    """Of the runs flagged as riskiest (top `share`), what fraction actually failed?"""
    k = max(1, int(len(scores) * share))
    top = np.argsort(-np.asarray(scores))[:k]
    return float(np.asarray(y_true)[top].mean())


def evaluate(y_true, scores):
    return {"roc_auc": float(roc_auc_score(y_true, scores)),
            "average_precision": float(average_precision_score(y_true, scores)),
            "precision_top10pct": precision_at_top(y_true, scores)}


def run(db_path="data/warehouse.duckdb", out_dir="data/marts"):
    with duckdb.connect(db_path, read_only=True) as con:
        df = con.execute("select * from mart_run_features").df()
    df["prev_result_same_branch"] = df["prev_result_same_branch"].astype(str)
    train, test = time_split(df)

    model = build_model().fit(train[CATEGORICAL + NUMERIC], train["failed"])
    scores = model.predict_proba(test[CATEGORICAL + NUMERIC])[:, 1]
    report = {
        "train_runs": len(train), "test_runs": len(test),
        "test_failure_rate": float(test["failed"].mean()),
        "test_period": [str(test["created_at"].min()), str(test["created_at"].max())],
        "model": evaluate(test["failed"], scores),
        "baseline_7d_failure_rate": evaluate(test["failed"], test["wf_fail_rate_7d"]),
    }
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    test.assign(failure_risk=scores)[["run_id", "workflow_id", "created_at", "failure_risk", "failed"]] \
        .to_csv(out / "run_failure_risk.csv", index=False)
    (out / "risk_model_report.json").write_text(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
