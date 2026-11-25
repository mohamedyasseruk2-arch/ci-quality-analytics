-- Features known BEFORE a run starts, for the failure-risk model. Windows only look backwards,
-- so no information from the run itself (or later runs) leaks into its features.
with r as (
    select * from {{ ref('stg_workflow_runs') }} where is_decisive
)
select
    run_id,
    workflow_id,
    created_at,
    trigger_type,
    dayofweek(created_at)  as day_of_week,
    hour(created_at)       as hour_of_day,
    coalesce(avg(is_failure::int) over (
        partition by workflow_id order by created_at
        range between interval 7 days preceding and interval 1 second preceding), 0) as wf_fail_rate_7d,
    coalesce(count(*) over (
        partition by workflow_id order by created_at
        range between interval 1 day preceding and interval 1 second preceding), 0) as wf_runs_24h,
    coalesce(lag(is_failure::int) over (
        partition by workflow_id, head_branch order by created_at), -1) as prev_result_same_branch,
    is_failure::int        as failed
from r
