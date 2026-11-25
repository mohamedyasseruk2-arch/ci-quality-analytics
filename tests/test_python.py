from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from ciqa import ingest, risk_model


class FakeGitHub:
    """Pretends the API holds one run per minute and enforces the 1,000-result cap."""

    def __init__(self, start, n):
        self.runs = [{"id": i, "created_at": start + timedelta(minutes=i), "run_attempt": 1}
                     for i in range(n)]
        self.queries = 0

    def paged(self, path, key, created, **_):
        self.queries += 1
        lo, hi = (datetime.strptime(x, "%Y-%m-%dT%H:%M:%SZ") for x in created.split(".."))
        hits = [r for r in self.runs if lo <= r["created_at"] <= hi]
        return iter(hits[: ingest.API_CAP])


def test_fetch_runs_splits_windows_that_hit_the_cap():
    start = datetime(2026, 11, 1)
    gh = FakeGitHub(start, 2500)
    got = ingest.fetch_runs(gh, "o/r", 1, start, start + timedelta(minutes=2499))
    assert sorted(r["id"] for r in got) == list(range(2500))  # nothing lost to the cap
    assert gh.queries > 1


def test_fetch_runs_by_day_covers_every_day_once():
    start = datetime(2026, 11, 1)
    gh = FakeGitHub(start, 3 * 24 * 60)  # three days, 1,440 runs a day (> cap)
    got = ingest.fetch_runs_by_day(gh, "o/r", 1, start, start + timedelta(days=3, seconds=-1), workers=2)
    assert len(got) == 3 * 24 * 60 and len({r["id"] for r in got}) == len(got)


def test_slim_keeps_only_listed_fields():
    assert ingest.slim({"a": 1, "b": 2, "secret": 3}, ["a", "b", "c"]) == {"a": 1, "b": 2, "c": None}


def test_time_split_keeps_test_set_in_the_future():
    df = pd.DataFrame({"created_at": pd.date_range("2026-01-01", periods=10, freq="D")[::-1], "x": range(10)})
    train, test = risk_model.time_split(df, test_share=0.3)
    assert len(test) == 3 and train["created_at"].max() < test["created_at"].min()


def test_precision_at_top():
    y = np.array([1, 0, 1, 0, 0, 0, 0, 0, 0, 0])
    scores = np.array([0.9, 0.8, 0.7, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1])
    assert risk_model.precision_at_top(y, scores, share=0.2) == 0.5
    assert risk_model.precision_at_top(y, scores, share=0.3) == pytest.approx(2 / 3)


def test_model_learns_a_simple_signal():
    rng = np.random.default_rng(0)
    n = 600
    df = pd.DataFrame({
        "workflow_id": rng.choice([1, 2], n), "trigger_type": rng.choice(["main", "pull_request"], n),
        "prev_result_same_branch": rng.choice(["-1", "0", "1"], n),
        "wf_fail_rate_7d": rng.uniform(0, 0.3, n), "wf_runs_24h": rng.integers(0, 50, n),
        "hour_of_day": rng.integers(0, 24, n), "day_of_week": rng.integers(0, 7, n)})
    df["failed"] = ((df["prev_result_same_branch"] == "1") & (rng.uniform(size=n) < 0.8)).astype(int)
    X = df[risk_model.CATEGORICAL + risk_model.NUMERIC]
    model = risk_model.build_model().fit(X[:450], df["failed"][:450])
    scores = model.predict_proba(X[450:])[:, 1]
    assert risk_model.evaluate(df["failed"][450:], scores)["roc_auc"] > 0.85
