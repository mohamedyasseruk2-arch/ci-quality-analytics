# CI quality analytics: Zephyr RTOS

[![tests](https://github.com/mohamedyasseruk2-arch/ci-quality-analytics/actions/workflows/tests.yml/badge.svg)](https://github.com/mohamedyasseruk2-arch/ci-quality-analytics/actions/workflows/tests.yml)

A data pipeline and analysis of **41,201 GitHub Actions runs** (3–23 Nov 2026) from the
[Zephyr RTOS](https://github.com/zephyrproject-rtos/zephyr) project, an open-source real-time OS that
runs on Arm Cortex-M and Cortex-A devices. It asks the questions a quality team would ask about a CI
system: where builds fail, which failures are flaky rather than real, how long the main branch stays
broken, and whether failures can be predicted before a run starts.

**Stack:** Python (ingestion, scikit-learn) · SQL with **dbt** on **DuckDB** (transformation and data
tests) · **Power BI** (dashboard) · pytest + GitHub Actions (CI)

![Power BI overview](docs/powerbi_page1.png)

## Power BI dashboard

[`powerbi/ci_quality.pbix`](powerbi/ci_quality.pbix) is built on the dbt marts: a star schema
(`fct_runs` with `dim_workflow` and a `Calendar` table), DAX measures for failure rate, re-run rate and
time to recover, and four pages. How it was built is in [`powerbi/BUILD_GUIDE.md`](powerbi/BUILD_GUIDE.md).

| Flaky jobs | Main-branch health | Failure risk |
|---|---|---|
| ![Flaky jobs](docs/powerbi_page2.png) | ![Main-branch health](docs/powerbi_page3.png) | ![Failure risk](docs/powerbi_page4.png) |

The risk page groups runs into bands by model score: runs scored High failed 26.5% of the time,
Medium 12.4% and Low 3.1%. The score ranks runs; it is not a calibrated probability.

## Findings

**1. 6.2% of runs (2,536) only passed after someone re-ran them.** Each one is a developer waiting
for a re-run, and a failure that told them nothing about their code.

**2. Gate jobs made the flaky problem look 60% bigger than it is.** The job that appeared most flaky,
`Check Twister Status / all jobs passed`, doesn't test anything: it only reports whether the other jobs
passed. 79% of gate-job failures (226 of 287) happened in the same attempt as a real job failure. Counting
gates as flaky double-counted the real cause, so the pipeline excludes them. That reduced the flaky count
from 264 to 165 events and moved the true worst offender, `twister-build`, to the top.

**3. Flaky failures look like infrastructure, not tests.** A flaky attempt fails after a median of
3.7 minutes, against 7.0 minutes for the retry that passes, and 21% fail within 2 minutes. That's before
most tests would have run, which points at setup, network or runner problems rather than the code under test.

**4. A runner-pool change coincided with fewer twister-build failures.** Builds on the runner pool used
until 5 Nov failed 9.2% of the time, against 4.2% on the pool that replaced it. That fits an
infrastructure fix, but the two pools also ran in different weeks, so code changes could explain part
of the difference.

**5. Most failures are caught before merge.** Pull-request runs fail 7.9% of the time against 4.6% on
`main`. When `twister` does break `main`, it stays broken for a median of 5.2 hours (9 breakages; worst 22 hours).

**6. Failure risk can be scored before a run starts.** A gradient-boosting model, trained on the first
80% of runs and tested on the last 20% in time order, flags runs that are 3.5x more likely to fail than
average. Of the riskiest 10% of runs, 26% failed, against a 7.3% base rate (ROC-AUC 0.78, compared with
0.70 for the workflow's own recent failure rate). It uses only what is known before the run starts:
workflow, trigger, time, recent failure rate, and whether the branch's previous run failed.

| Workflow | Runs | Failure rate | Re-run rate | Median minutes |
|---|---:|---:|---:|---:|
| Compliance Checks | 9,543 | 15.0% | 8.3% | 3.9 |
| Run tests with twister | 9,263 | 9.8% | 7.8% | 19.4 |
| Documentation Build | 9,070 | 3.5% | 7.2% | 11.2 |
| Coding Guidelines | 7,751 | 3.4% | 9.3% | 1.8 |
| Hello World (Multiplatform) | 1,898 | 1.4% | 2.4% | 11.3 |
| BabbleSim Tests | 1,661 | 7.4% | 5.7% | 9.7 |

*Failure rate = failures / runs that reached a verdict (cancelled and skipped runs excluded).*

## Pipeline

```
GitHub REST API ──► src/ciqa/ingest.py ──► data/raw/*.jsonl
                     day-by-day parallel fetch; splits windows that hit the 1,000-result cap;
                     retries dropped connections; job attempts fetched only for re-run runs
        │
        ▼
dbt on DuckDB (dbt/models)
  staging   stg_workflow_runs, stg_job_attempts      typing, timings, trigger type, gate flag
  marts     fct_runs, dim_workflow                   star schema for Power BI
            mart_workflow_daily                      failure rate, re-runs, p50/p90 duration
            mart_flaky_jobs                          fail -> pass on re-run of the same commit
            mart_main_recovery                       main-branch breakages and time to recover
            mart_run_features                        leak-free features for the risk model
  22 data tests: unique/not-null keys, accepted values, referential integrity, rates in [0, 1],
  no target leakage, recovery after breakage
        │
        ├──► src/ciqa/risk_model.py   scikit-learn, time-based split, compared with a baseline
        └──► src/ciqa/export.py       data/marts/*.csv ──► Power BI report (powerbi/)
```

## Testing

`pytest` (11 tests, run in CI) covers the API pagination and cap-splitting logic against a fake API,
the model utilities, and **builds the whole dbt project on a small hand-made dataset with known
answers**: one genuinely flaky job, one gate job, one real failure, one main-branch breakage. It then
checks that each mart reports exactly those answers.

## Run it

```bash
pip install -r requirements.txt
export GITHUB_TOKEN=...                          # any token; public data only
PYTHONPATH=src python -m ciqa.ingest --days 21   # about 15 minutes
dbt build --project-dir dbt --profiles-dir dbt   # models + data tests
PYTHONPATH=src python -m ciqa.risk_model
PYTHONPATH=src python -m ciqa.export             # CSVs for Power BI
python -m pytest -v
```

Raw API data isn't committed (it can be regenerated); the exported marts in `data/marts/` are, so the
Power BI report can be opened without running the pipeline.
