-- The first run of each workflow has no history, so its backward-looking rate must be 0.
-- A non-zero value would mean the window included the run itself (target leakage).
with firsts as (
    select *, row_number() over (partition by workflow_id order by created_at) as rn
    from {{ ref('mart_run_features') }}
)
select * from firsts where rn = 1 and wf_fail_rate_7d <> 0
