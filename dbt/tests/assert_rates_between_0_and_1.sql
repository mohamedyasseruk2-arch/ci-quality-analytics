-- Every rate in the marts must be a proportion.
select 'daily' as mart, failure_rate as rate from {{ ref('mart_workflow_daily') }}
where failure_rate < 0 or failure_rate > 1
union all
select 'flaky', flaky_share_of_reruns from {{ ref('mart_flaky_jobs') }}
where flaky_share_of_reruns < 0 or flaky_share_of_reruns > 1
