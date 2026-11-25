"""README charts from the warehouse (the Power BI report covers the interactive views)."""
import duckdb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

con = duckdb.connect("data/warehouse.duckdb", read_only=True)
all_jobs = con.execute("""
    with a as (select * from stg_job_attempts),
    ev as (select distinct f.run_id, f.job_family, f.is_gate from a f join a s
           on s.run_id = f.run_id and s.job_name = f.job_name and s.run_attempt > f.run_attempt
           where f.conclusion = 'failure' and s.conclusion = 'success')
    select job_family, is_gate, count(*) n from ev group by all order by n desc limit 8""").df()

fig, ax = plt.subplots(figsize=(9, 4.2), dpi=150)
colors = ["#b0b7c3" if g else "#1f4e79" for g in all_jobs["is_gate"]]
labels = [j if len(j) < 48 else j[:45] + "..." for j in all_jobs["job_family"]]
ax.barh(labels[::-1], all_jobs["n"][::-1], color=colors[::-1])
for y, v in enumerate(all_jobs["n"][::-1]):
    ax.text(v + 1, y, str(v), va="center", fontsize=8)
ax.set_title("Zephyr CI: runs where a job failed, then passed on re-run (3-23 Nov 2026)", loc="left", fontsize=10)
ax.text(0.99, 0.04, "grey = gate jobs, excluded as symptoms, not causes", transform=ax.transAxes,
        ha="right", fontsize=8, color="#555")
ax.spines[["top", "right"]].set_visible(False)
ax.tick_params(labelsize=8)
fig.tight_layout()
fig.savefig("docs/flaky_jobs.png")
print("saved docs/flaky_jobs.png")
