"""Build the dbt project on a small hand-made dataset whose answers are known, then check the marts."""
import json
import os
from pathlib import Path

import duckdb
import pytest
from dbt.cli.main import dbtRunner

ROOT = Path(__file__).resolve().parents[1]
WF = 111


def run(i, created, conclusion, *, event="push", branch="main", attempt=1, minutes=10):
    start = f"2026-11-0{created[0]}T{created[1]:02d}:00:00Z"
    end_h = created[1] + minutes // 60
    end = f"2026-11-0{created[0]}T{end_h:02d}:{minutes % 60:02d}:00Z"
    return {"id": i, "name": "Build", "workflow_id": WF, "event": event, "status": "completed",
            "conclusion": conclusion, "run_attempt": attempt, "run_number": i, "head_branch": branch,
            "head_sha": f"sha{i}", "created_at": start, "run_started_at": start, "updated_at": end,
            "html_url": f"https://example/{i}"}


def job(i, run_id, attempt, name, conclusion):
    return {"id": i, "run_id": run_id, "run_attempt": attempt, "workflow_name": "Build", "name": name,
            "status": "completed", "conclusion": conclusion, "started_at": "2026-11-02T10:00:00Z",
            "completed_at": "2026-11-02T10:05:00Z", "runner_name": "r1"}


RUNS = [
    # main branch: success, then broken for two runs, then fixed (day 1, hours 08-11)
    run(1, (1, 8), "success"),
    run(2, (1, 9), "failure"),
    run(3, (1, 10), "failure"),
    run(4, (1, 11), "success", minutes=30),
    # pull requests on day 2; runs 10 and 11 were re-run
    run(10, (2, 9), "success", event="pull_request", branch="pr-a", attempt=2),
    run(11, (2, 10), "failure", event="pull_request", branch="pr-b", attempt=2),
    run(12, (2, 11), "cancelled", event="pull_request", branch="pr-c"),
]
JOBS = [
    # run 10: shard "unit (1)" failed then passed on re-run -> flaky; lint passed both times
    job(100, 10, 1, "unit (1)", "failure"), job(101, 10, 2, "unit (1)", "success"),
    job(102, 10, 1, "lint", "success"), job(103, 10, 2, "lint", "success"),
    # the gate job failed with it and passed with it: a symptom, so it must NOT count as flaky
    job(104, 10, 1, "Status / all jobs passed", "failure"), job(105, 10, 2, "Status / all jobs passed", "success"),
    # run 11: shard "unit (2)" failed both times -> a real failure, not flaky
    job(110, 11, 1, "unit (2)", "failure"), job(111, 11, 2, "unit (2)", "failure"),
]


@pytest.fixture(scope="module")
def con(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("ciqa")
    for sub, rows in [("workflow_runs", RUNS), ("job_attempts", JOBS)]:
        (tmp / sub).mkdir()
        (tmp / sub / f"{WF}.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    db = tmp / "test.duckdb"
    os.environ["CIQA_DB"] = db.as_posix()
    result = dbtRunner().invoke([
        "build", "--project-dir", str(ROOT / "dbt"), "--profiles-dir", str(ROOT / "dbt"),
        "--vars", json.dumps({"raw_dir": tmp.as_posix()}), "--quiet"])
    assert result.success, result.exception
    with duckdb.connect(str(db)) as c:
        yield c


def q(con, sql):
    return con.execute(sql).fetchall()


def test_flaky_job_detected_gate_and_real_failure_ignored(con):
    rows = q(con, "select workflow_name, job_family, flaky_events, rerun_runs, flaky_share_of_reruns "
                  "from mart_flaky_jobs")
    # 'unit' shards appeared in 2 re-run runs; only one flipped fail -> pass
    assert rows == [("Build", "unit", 1, 2, 0.5)]


def test_main_branch_recovery_time(con):
    rows = q(con, "select failing_runs, hours_to_recover from mart_main_recovery")
    # broke at 09:00 (run 2), fixed by run 4, which finished at 11:30
    assert rows == [(2, 2.5)]


def test_daily_failure_rate_excludes_cancelled(con):
    rows = dict(q(con, "select run_date::varchar, failure_rate from mart_workflow_daily"))
    assert rows["2026-11-01"] == pytest.approx(0.5)   # 2 of 4
    assert rows["2026-11-02"] == pytest.approx(0.5)   # 1 of 2 decisive (cancelled excluded)


def test_rerun_flags(con):
    rows = dict(q(con, "select run_id, passed_after_rerun from fct_runs where was_rerun"))
    assert rows == {10: True, 11: False}


def test_features_only_look_backwards(con):
    rows = q(con, "select run_id, wf_fail_rate_7d, prev_result_same_branch from mart_run_features "
                  "order by created_at")
    rates = {r[0]: r[1] for r in rows}
    assert rates[1] == 0                         # no history yet
    assert rates[3] == pytest.approx(0.5)        # before run 3: success, failure
    assert rates[4] == pytest.approx(2 / 3)      # before run 4: s, f, f
    prev = {r[0]: r[2] for r in rows}
    assert prev[1] == -1 and prev[4] == 1        # run 4's previous main run failed
