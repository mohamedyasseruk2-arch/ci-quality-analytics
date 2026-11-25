-- Main-branch breakages: each episode starts at a failure that follows a success (or the
-- first run) and ends at the next success. Time to recover = start -> fixing run finished.
with main_runs as (
    select workflow_id, run_id, created_at, finished_at, is_failure
    from {{ ref('stg_workflow_runs') }}
    where trigger_type = 'main' and is_decisive
),
flagged as (
    select *,
        is_failure and coalesce(not lag(is_failure) over w, true) as starts_episode
    from main_runs
    window w as (partition by workflow_id order by created_at)
),
episodes as (
    select *, sum(starts_episode::int) over (partition by workflow_id order by created_at) as episode_no
    from flagged
),
starts as (
    select workflow_id, episode_no, min(created_at) as broke_at, count(*) as failing_runs
    from episodes where is_failure and episode_no > 0
    group by workflow_id, episode_no
)
select
    s.workflow_id,
    s.episode_no,
    s.broke_at,
    s.failing_runs,
    min(r.finished_at) as recovered_at,
    date_diff('minute', s.broke_at, min(r.finished_at)) / 60.0 as hours_to_recover
from starts s
left join main_runs r
  on r.workflow_id = s.workflow_id and not r.is_failure and r.created_at > s.broke_at
group by s.workflow_id, s.episode_no, s.broke_at, s.failing_runs
