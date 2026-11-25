"""Pull GitHub Actions run history for a repo's build/test workflows into raw JSONL.

Usage:
    GITHUB_TOKEN=... python -m ciqa.ingest --days 21

One file per workflow: data/raw/workflow_runs/<id>.jsonl and data/raw/job_attempts/<id>.jsonl.
Re-running resumes: workflows already on disk are skipped (use --overwrite to refresh).

Two API limits shape the design:
- A runs listing returns at most 1,000 results per query, so any time window that hits the
  cap is split in half and fetched again.
- Fetching jobs for every run would exhaust the rate limit, so jobs (with every attempt) are
  fetched only for runs that were re-run (run_attempt > 1). That is where flakiness shows up.
"""
import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

API = "https://api.github.com"
API_CAP = 1000

# Build and test workflows of zephyrproject-rtos/zephyr. Bots (AI review, labelling, backports,
# stale-issue cleanup) and publishing jobs are left out: they say nothing about code quality.
ZEPHYR_WORKFLOWS = {
    15473324: "Run tests with twister",
    51867429: "BabbleSim Tests",
    8266151: "Build with Clang/LLVM",
    15198207: "Code Coverage with codecov",
    7151775: "Coding Guidelines",
    1537755: "Compliance Checks",
    2811387: "Devicetree script tests",
    517002: "Documentation Build",
    74917153: "Hello World (Multiplatform)",
    9958257: "Footprint Delta",
    8337529: "Scripts tests",
    4099206: "Twister TestSuite",
    69822554: "Twister BlackBox TestSuite",
    503893: "Zephyr West Command Tests",
    71754766: "Misc. Pylib Scripts TestSuite",
    213175170: "Run Bluetooth Classic Simulation tests",
}

RUN_FIELDS = ["id", "name", "workflow_id", "event", "status", "conclusion", "run_attempt", "run_number",
              "head_branch", "head_sha", "created_at", "run_started_at", "updated_at", "html_url"]
JOB_FIELDS = ["id", "run_id", "run_attempt", "workflow_name", "name", "status", "conclusion",
              "started_at", "completed_at", "runner_name"]


class GitHub:
    def __init__(self, token=None, session=None):
        self.s = session or requests.Session()
        self.s.headers.update({"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
        if token:
            self.s.headers["Authorization"] = f"Bearer {token}"
        self.calls = 0

    def get(self, path, **params):
        for attempt in range(5):
            self.calls += 1
            try:
                r = self.s.get(f"{API}{path}", params=params, timeout=60)
            except (requests.ConnectionError, requests.Timeout):
                time.sleep(2 ** attempt)  # dropped connection: back off and retry
                continue
            if r.status_code in (403, 429) and r.headers.get("X-RateLimit-Remaining") == "0":
                wait = max(int(r.headers.get("X-RateLimit-Reset", time.time() + 60)) - time.time(), 1)
                print(f"rate limited, sleeping {wait:.0f}s", flush=True)
                time.sleep(wait + 1)
                continue
            if r.status_code >= 500:
                time.sleep(2 ** attempt)
                continue
            r.raise_for_status()
            return r.json()
        raise RuntimeError(f"GET {path} kept failing")

    def paged(self, path, key, **params):
        page = 1
        while True:
            items = self.get(path, per_page=100, page=page, **params).get(key, [])
            yield from items
            if len(items) < 100:
                return
            page += 1


def slim(obj, fields):
    return {f: obj.get(f) for f in fields}


def fetch_runs(gh, repo, workflow_id, start, end):
    """Completed runs created in [start, end]; windows that hit the API cap are split in half."""
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    runs = [slim(r, RUN_FIELDS) for r in gh.paged(
        f"/repos/{repo}/actions/workflows/{workflow_id}/runs", "workflow_runs",
        created=f"{start.strftime(fmt)}..{end.strftime(fmt)}", status="completed")]
    if len(runs) >= API_CAP and end - start > timedelta(minutes=10):
        mid = start + (end - start) / 2
        runs = (fetch_runs(gh, repo, workflow_id, start, mid)
                + fetch_runs(gh, repo, workflow_id, mid + timedelta(seconds=1), end))
    return list({r["id"]: r for r in runs}.values())


def fetch_runs_by_day(gh, repo, workflow_id, start, end, workers=6):
    """Fetch one day per request in parallel (each day is split further only if it hits the cap)."""
    days = []
    day = start
    while day <= end:
        days.append((day, min(day + timedelta(days=1, seconds=-1), end)))
        day += timedelta(days=1)
    with ThreadPoolExecutor(workers) as pool:
        chunks = pool.map(lambda d: fetch_runs(gh, repo, workflow_id, *d), days)
    return list({r["id"]: r for chunk in chunks for r in chunk}.values())


def fetch_job_attempts(gh, repo, runs, workers=6):
    """Jobs for every re-run run. Runs whose job list the API can't serve are skipped and
    returned separately, so one bad run doesn't lose the whole workflow (and gaps are visible)."""
    rerun = [r for r in runs if (r["run_attempt"] or 1) > 1]

    def jobs_for(run):
        try:
            return [slim(j, JOB_FIELDS) for j in
                    gh.paged(f"/repos/{repo}/actions/runs/{run['id']}/jobs", "jobs", filter="all")], None
        except (RuntimeError, requests.RequestException):
            return [], run["id"]

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(jobs_for, rerun))
    jobs = [j for chunk, _ in results for j in chunk]
    skipped = [run_id for _, run_id in results if run_id is not None]
    return jobs, skipped


def write_jsonl(path, rows):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    tmp.replace(path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default="zephyrproject-rtos/zephyr")
    ap.add_argument("--days", type=int, default=21)
    ap.add_argument("--end", default=None, help="last day (YYYY-MM-DD), default yesterday")
    ap.add_argument("--out", default="data/raw")
    ap.add_argument("--overwrite", action="store_true")
    args = ap.parse_args(argv)

    gh = GitHub(os.environ.get("GITHUB_TOKEN"))
    out = Path(args.out)
    for sub in ("workflow_runs", "job_attempts"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    last = date.fromisoformat(args.end) if args.end else date.today() - timedelta(days=1)
    end = datetime.combine(last, datetime.max.time()).replace(microsecond=0)
    start = datetime.combine(last - timedelta(days=args.days - 1), datetime.min.time())

    for wf_id, wf_name in ZEPHYR_WORKFLOWS.items():
        runs_file = out / "workflow_runs" / f"{wf_id}.jsonl"
        if runs_file.exists() and not args.overwrite:
            continue
        t0, calls0 = time.time(), gh.calls
        runs = fetch_runs_by_day(gh, args.repo, wf_id, start, end)
        jobs, skipped = fetch_job_attempts(gh, args.repo, runs)
        write_jsonl(out / "job_attempts" / f"{wf_id}.jsonl", jobs)
        (out / "job_attempts" / f"{wf_id}.skipped.json").write_text(json.dumps(skipped))
        write_jsonl(runs_file, runs)  # written last: marks this workflow as complete
        print(f"{wf_name}: {len(runs)} runs, {len(jobs)} job attempts, {len(skipped)} runs' jobs "
              f"unavailable ({gh.calls - calls0} calls, {time.time() - t0:.0f}s)", flush=True)
    (out / "_meta.json").write_text(json.dumps({
        "repo": args.repo, "start": start.isoformat(), "end": end.isoformat(),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}, indent=2))


if __name__ == "__main__":
    main()
