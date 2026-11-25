-- One row per job per attempt (only collected for runs that were re-run).
with src as (
    select *
    from read_json(
        '{{ var("raw_dir") }}/job_attempts/*.jsonl',
        format = 'newline_delimited',
        columns = {
            id: 'BIGINT', run_id: 'BIGINT', run_attempt: 'INTEGER', workflow_name: 'VARCHAR',
            name: 'VARCHAR', status: 'VARCHAR', conclusion: 'VARCHAR', started_at: 'TIMESTAMP',
            completed_at: 'TIMESTAMP', runner_name: 'VARCHAR'
        }
    )
)

select
    id                       as job_id,
    run_id,
    run_attempt,
    workflow_name,
    name                     as job_name,
    -- matrix jobs are named like "twister-build (3)": group the shards under one job family
    trim(regexp_replace(name, '\s*\(.*\)$', '')) as job_family,
    -- gate jobs ("... / all jobs passed") only aggregate other jobs: they fail BECAUSE something
    -- else failed, so counting them as flaky would double-count the real cause
    name ilike '%all jobs passed%' as is_gate,
    conclusion,
    started_at,
    completed_at,
    date_diff('second', started_at, completed_at) / 60.0 as duration_min,
    runner_name
from src
where status = 'completed'
