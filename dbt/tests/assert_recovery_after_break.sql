select * from {{ ref('mart_main_recovery') }}
where recovered_at is not null and recovered_at <= broke_at
