-- Run-level fact table for Power BI. Only runs that reached a verdict (success/failure) count
-- towards failure rates; cancelled/skipped runs are kept but flagged.
select
    run_id, workflow_id, trigger_type, event, conclusion, is_failure, is_decisive,
    run_attempt, was_rerun, passed_after_rerun, head_branch, head_sha,
    created_at, run_date, dayofweek(created_at) as day_of_week, hour(created_at) as hour_of_day,
    duration_min, queue_min, html_url
from {{ ref('stg_workflow_runs') }}
