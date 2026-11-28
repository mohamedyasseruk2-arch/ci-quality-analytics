# Building the Power BI report (about 45 minutes)

The data comes from the dbt marts, exported to `data/marts/*.csv`. Save the finished report as
`powerbi/ci_quality.pbix` and export each page as a PNG into `docs/` for the README.

## 1. Load the data (5 min)

**Home → Get data → Text/CSV**, then load each of these from `data/marts/`:

| File | What it is |
|---|---|
| `dim_workflow.csv` | One row per workflow |
| `fct_runs.csv` | One row per CI run (the main fact table) |
| `mart_workflow_daily.csv` | Daily KPIs per workflow |
| `mart_flaky_jobs.csv` | Flaky job families |
| `mart_main_recovery.csv` | Main-branch breakages and time to recover |
| `run_failure_risk.csv` | Model risk score for each run in the test period |

For each one, click **Transform Data** before loading and check that `is_failure`, `is_decisive`,
`was_rerun` and `passed_after_rerun` are type *True/False*, dates are *Date*, timestamps are
*Date/Time*, and ids are *Whole Number*. Then **Close & Apply**.

## 2. Model (5 min)

**Modeling → New table**, to add a date table:

```DAX
Calendar = CALENDAR ( MIN ( fct_runs[run_date] ), MAX ( fct_runs[run_date] ) )
```

In **Model view**, drag to create these relationships (all one-to-many, single direction):

- `dim_workflow[workflow_id]` → `fct_runs[workflow_id]`
- `dim_workflow[workflow_id]` → `mart_workflow_daily[workflow_id]`
- `dim_workflow[workflow_id]` → `mart_main_recovery[workflow_id]`
- `Calendar[Date]` → `fct_runs[run_date]`
- `Calendar[Date]` → `mart_workflow_daily[run_date]`
- `dim_workflow[workflow_id]` → `run_failure_risk[workflow_id]` (so page 4 can show workflow names;
  don't also link `run_failure_risk` to `fct_runs`, which would create an ambiguous path)

## 3. Measures (10 min)

Select `fct_runs`, then **New measure** for each:

```DAX
Total Runs = COUNTROWS ( fct_runs )
Decisive Runs = CALCULATE ( COUNTROWS ( fct_runs ), fct_runs[is_decisive] = TRUE () )
Failures = CALCULATE ( COUNTROWS ( fct_runs ), fct_runs[is_failure] = TRUE () )
Failure Rate = DIVIDE ( [Failures], [Decisive Runs] )
Re-run Rate = DIVIDE ( CALCULATE ( COUNTROWS ( fct_runs ), fct_runs[was_rerun] = TRUE () ), [Total Runs] )
Passed Only After Re-run = CALCULATE ( COUNTROWS ( fct_runs ), fct_runs[passed_after_rerun] = TRUE () )
Median Duration (min) = MEDIAN ( fct_runs[duration_min] )
Flaky Events = SUM ( mart_flaky_jobs[flaky_events] )
Main Breakages = COUNTROWS ( mart_main_recovery )
Median Hours to Recover = MEDIAN ( mart_main_recovery[hours_to_recover] )
```

Format `Failure Rate` and `Re-run Rate` as **Percentage, 1 decimal**.

## 4. Pages (25 min)

**Page 1: Overview**
- Slicers: `dim_workflow[workflow_name]`, `fct_runs[trigger_type]`
- Cards: Total Runs, Failure Rate, Re-run Rate, Flaky Events, Median Hours to Recover
- Line chart: X = `Calendar[Date]`, Y = Failure Rate
- Bar chart: Y = `dim_workflow[workflow_name]`, X = Failure Rate, sorted descending

**Page 2: Flaky jobs**
- Bar chart: Y = `mart_flaky_jobs[job_family]`, X = Flaky Events, Top N = 10 (Filters pane)
- Table: workflow_name, job_family, flaky_events, rerun_runs, flaky_share_of_reruns

**Page 3: Main-branch health**
- Cards: Main Breakages, Median Hours to Recover
- Bar chart: Y = `dim_workflow[workflow_name]`, X = Median Hours to Recover
- Table: broke_at, workflow_name, failing_runs, hours_to_recover, sorted by hours_to_recover

**Page 4: Failure risk**
- In `run_failure_risk`, **New column**:
  ```DAX
  Risk Band = SWITCH ( TRUE (), run_failure_risk[failure_risk] >= 0.7, "High",
                       run_failure_risk[failure_risk] >= 0.4, "Medium", "Low" )
  ```
- Clustered column: X = Risk Band, Y = Average of `failed` (actual failure rate per band)
- Table: the 20 riskiest runs (run_id, workflow_name, failure_risk, failed)

## 5. Finish

- **File → Save as** `powerbi/ci_quality.pbix`
- **File → Export → Export to PDF**, or screenshot each page into `docs/powerbi_page1.png` and so on
- Tell Claude when it's done, and the screenshots will be added to the README
