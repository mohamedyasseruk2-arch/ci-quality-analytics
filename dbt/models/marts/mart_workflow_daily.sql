-- Daily quality KPIs per workflow: volume, failure rate, re-run rate and duration percentiles.
select
    run_date,
    workflow_id,
    count(*)                                                     as runs,
    count(*) filter (where is_decisive)                          as decisive_runs,
    count(*) filter (where is_failure)                           as failures,
    count(*) filter (where is_failure) / nullif(count(*) filter (where is_decisive), 0) as failure_rate,
    count(*) filter (where was_rerun)                            as reruns,
    count(*) filter (where passed_after_rerun)                   as passed_after_rerun,
    median(duration_min) filter (where is_decisive)              as median_duration_min,
    quantile_cont(duration_min, 0.9) filter (where is_decisive)  as p90_duration_min,
    median(queue_min)                                            as median_queue_min
from {{ ref('stg_workflow_runs') }}
group by run_date, workflow_id
