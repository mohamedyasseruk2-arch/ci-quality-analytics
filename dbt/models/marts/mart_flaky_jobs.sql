-- Flaky job = within the same run, the job FAILED on one attempt and SUCCEEDED on a later
-- attempt, with no code change in between (re-runs reuse the same commit).
with attempts as (
    select run_id, workflow_name, job_name, job_family, run_attempt, conclusion
    from {{ ref('stg_job_attempts') }}
    where not is_gate
),
flaky_events as (
    select distinct f.run_id, f.workflow_name, f.job_name, f.job_family
    from attempts f
    join attempts s
      on s.run_id = f.run_id
     and s.job_name = f.job_name
     and s.run_attempt > f.run_attempt
    where f.conclusion = 'failure' and s.conclusion = 'success'
),
rerun_exposure as (
    -- how many re-run runs each job family appeared in (the denominator)
    select workflow_name, job_family, count(distinct run_id) as rerun_runs
    from attempts group by all
)
select
    e.workflow_name,
    e.job_family,
    count(*)                         as flaky_events,
    count(distinct e.run_id)         as runs_affected,
    x.rerun_runs,
    count(distinct e.run_id) / x.rerun_runs as flaky_share_of_reruns
from flaky_events e
join rerun_exposure x using (workflow_name, job_family)
group by e.workflow_name, e.job_family, x.rerun_runs
order by flaky_events desc
