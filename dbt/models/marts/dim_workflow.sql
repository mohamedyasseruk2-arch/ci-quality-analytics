select
    workflow_id,
    any_value(workflow_name) as workflow_name,
    count(*)                 as total_runs,
    min(run_date)            as first_seen,
    max(run_date)            as last_seen
from {{ ref('stg_workflow_runs') }}
group by workflow_id
