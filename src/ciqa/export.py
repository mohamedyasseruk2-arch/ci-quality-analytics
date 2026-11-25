"""Export the dbt marts from DuckDB to CSV for Power BI (data/marts/*.csv)."""
from pathlib import Path

import duckdb

TABLES = ["dim_workflow", "fct_runs", "mart_workflow_daily", "mart_flaky_jobs", "mart_main_recovery"]


def export(db_path="data/warehouse.duckdb", out_dir="data/marts"):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    counts = {}
    with duckdb.connect(db_path, read_only=True) as con:
        for t in TABLES:
            dest = (out / f"{t}.csv").as_posix()
            con.execute(f"copy (select * from {t}) to '{dest}' (header, delimiter ',')")
            counts[t] = con.execute(f"select count(*) from {t}").fetchone()[0]
    return counts


if __name__ == "__main__":
    for table, n in export().items():
        print(f"{table}: {n} rows")
