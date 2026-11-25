-- One row per workflow run (latest attempt), typed and with derived timing fields.
with src as (
    select *
    from read_json(
        '{{ var("raw_dir") }}/workflow_runs/*.jsonl',
        format = 'newline_delimited',
        columns = {
            id: 'BIGINT', name: 'VARCHAR', workflow_id: 'BIGINT', event: 'VARCHAR',
            status: 'VARCHAR', conclusion: 'VARCHAR', run_attempt: 'INTEGER', run_number: 'INTEGER',
            head_branch: 'VARCHAR', head_sha: 'VARCHAR', created_at: 'TIMESTAMP',
            run_started_at: 'TIMESTAMP', updated_at: 'TIMESTAMP', html_url: 'VARCHAR'
        }
    )
)

select
    id                                             as run_id,
    workflow_id,
    name                                           as workflow_name,
    event,
    case when event = 'push' and head_branch = 'main' then 'main'
         when event in ('pull_request', 'pull_request_target') then 'pull_request'
         else 'other' end                          as trigger_type,
    conclusion,
    conclusion = 'failure'                         as is_failure,
    conclusion in ('success', 'failure')           as is_decisive,
    run_attempt,
    run_attempt > 1                                as was_rerun,
    run_attempt > 1 and conclusion = 'success'     as passed_after_rerun,
    head_branch,
    head_sha,
    created_at,
    run_started_at,
    updated_at                                     as finished_at,
    cast(created_at as date)                       as run_date,
    date_diff('second', run_started_at, updated_at) / 60.0 as duration_min,
    date_diff('second', created_at, run_started_at) / 60.0 as queue_min,
    html_url
from src
