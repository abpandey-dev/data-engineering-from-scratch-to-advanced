import numpy as np
import pandas as pd

TASKS = [
    ("extract_orders", "", 20), ("extract_customers", "", 10), ("extract_products", "", 5), ("extract_clicks", "", 25),
    ("validate_orders", "extract_orders", 5), ("stage_orders", "validate_orders", 10),
    ("stage_customers", "extract_customers", 8), ("stage_products", "extract_products", 4),
    ("stage_clicks", "extract_clicks", 15),
    ("transform_orders", "stage_orders;stage_customers;stage_products", 30),
    ("sessionize_clicks", "stage_clicks", 20), ("build_marts", "transform_orders;sessionize_clicks", 15),
    ("data_tests", "build_marts", 6), ("publish_dashboard", "data_tests", 3),
]


def make_data(rng):
    dag = pd.DataFrame(TASKS, columns=["task_id", "upstream", "duration_min"])
    runs = []
    for day in range(30):
        date = (pd.Timestamp("2026-10-01") + pd.Timedelta(days=day)).strftime("%Y-%m-%d")
        end = {}
        for task, up, dur in TASKS:
            start = max([300] + [end[u] for u in up.split(";") if u])
            d = dur * rng.uniform(0.85, 1.25)
            if task == "transform_orders":
                d = dur * (1 + day * 0.045) * rng.uniform(0.95, 1.1)
            if task == "extract_clicks" and day in (11, 23):
                d = dur * 3.5
            end[task] = round(start + d, 1)
            runs.append((date, task, round(start, 1), end[task]))
    return {"orch_dag.csv": dag, "orch_runs.csv": pd.DataFrame(runs, columns=["run_date", "task_id", "start_min", "end_min"])}


PROJECT = dict(
    slug="pipeline-orchestrator",
    title="Build a Mini Airflow: DAGs, Retries, Backfills and SLAs",
    role="Data Engineer / Platform Engineer",
    level="Intermediate",
    hours="6–8",
    prereq="Python for Pipelines, Pipeline Patterns, Orchestration With Airflow, Data Quality & Observability",
    summary="Understand orchestration by building its core: parse a DAG and catch cycles, find the critical path, schedule tasks on limited workers, propagate retries and failures, plan a backfill, find SLA misses and their cause, and trigger DAGs from dataset updates.",
    skills=["DAGs", "topological sort", "critical path", "worker slots", "retries", "upstream_failed", "backfill", "SLAs", "dataset triggers"],
    brief="""
**The situation.** Your company's daily pipeline is 14 tasks: extract four sources, validate and stage them, transform, build marts, run data tests and publish the dashboard. It runs on Airflow, and recently it has been finishing **after 07:00**, when the business opens the dashboard. Nobody can say why.

Before you tune it, you'll build the core of an orchestrator yourself — dependency ordering, scheduling, retries, backfills and SLA checks — so you understand exactly what Airflow (or Dagster, or Prefect) is doing. Then you'll use 30 days of run history to find what's making the pipeline late.
""",
    deliverable="a DAG parser with cycle detection, the critical path and minimum run time, a worker-limited schedule, a retry/failure propagation engine, a backfill plan, an SLA report naming the task to fix, and a dataset-triggered scheduler.",
    data_notes="""
**orch_dag.csv** — the pipeline: `task_id`, `upstream` (task ids it waits for, separated by `;`, empty for none) and `duration_min` (typical minutes).

**orch_runs.csv** — 30 days of history (1–30 October 2026): `run_date, task_id, start_min, end_min`, in minutes after midnight. The pipeline starts at 300 (05:00); the SLA is **420 (07:00)**.
""",
    setup="""
dag = load("orch_dag.csv").fillna("")
runs = load("orch_runs.csv")
SLA = 420
DEPS = {r.task_id: [u for u in r.upstream.split(";") if u] for r in dag.itertuples()}
DURATION = dict(zip(dag["task_id"], dag["duration_min"]))
""",
    milestones=[
        dict(title="Order the DAG and catch cycles",
             task="""
Write `topo_order(deps)` where `deps` maps each task to the tasks it waits for. Use **Kahn's algorithm**: repeatedly run the tasks whose upstreams are all done, taking ready tasks in **alphabetical order** each time (so the answer is deterministic). If some tasks can never run, there's a **cycle**: raise `ValueError("cycle: " + ", ".join(sorted(stuck)))`.

The check orders the real DAG and also tries a broken one.
""",
             hint="Count remaining upstreams per task; keep a sorted list (or a heap) of ready tasks; when you finish a task, decrement its downstreams.",
             starter="""
def topo_order(deps):
    raise NotImplementedError


def cycle_message():
    try:
        topo_order({"a": [], "b": ["a", "d"], "c": ["b"], "d": ["c"]})
    except ValueError as e:
        return str(e)
""",
             solution="""
import heapq


def topo_order(deps):
    waiting = {t: len(u) for t, u in deps.items()}
    downstream = {t: [] for t in deps}
    for t, ups in deps.items():
        for u in ups:
            downstream[u].append(t)
    ready = [t for t, n in waiting.items() if n == 0]
    heapq.heapify(ready)
    order = []
    while ready:
        t = heapq.heappop(ready)
        order.append(t)
        for d in downstream[t]:
            waiting[d] -= 1
            if waiting[d] == 0:
                heapq.heappush(ready, d)
    if len(order) < len(deps):
        raise ValueError("cycle: " + ", ".join(sorted(set(deps) - set(order))))
    return order


def cycle_message():
    try:
        topo_order({"a": [], "b": ["a", "d"], "c": ["b"], "d": ["c"]})
    except ValueError as e:
        return str(e)
""",
             call="[topo_order(DEPS), cycle_message()]"),
        dict(title="Find the critical path",
             task="""
With unlimited workers, the pipeline can't finish faster than its **critical path** — the longest chain of dependent tasks. Write `critical_path(deps, duration)` returning `[minimum total minutes, [tasks on the critical path in order]]`.

Earliest finish of a task = its duration + the latest finish among its upstreams. Walk back from the task that finishes last, each time choosing the upstream that finishes latest.
""",
             starter="""
def critical_path(deps, duration):
    raise NotImplementedError
""",
             solution="""
def critical_path(deps, duration):
    finish = {}
    for t in topo_order(deps):
        finish[t] = duration[t] + max((finish[u] for u in deps[t]), default=0)
    t = max(finish, key=finish.get)
    path = [t]
    while deps[t]:
        t = max(deps[t], key=finish.get)
        path.append(t)
    return [max(finish.values()), path[::-1]]
""",
             call="critical_path(DEPS, DURATION)",
             after="Speeding up a task **off** the critical path doesn't make the pipeline finish sooner. That's the first thing to check before optimising anything."),
        dict(title="Schedule on limited workers",
             task="""
Real clusters have limited slots. Write `schedule(deps, duration, slots)` simulating a scheduler: at time 0 and whenever a task finishes, start ready tasks (all upstreams done) while slots are free, choosing the ready task with the **longest duration first** (ties alphabetical). Return `[makespan in minutes, {task: start_minute}]` for the real DAG with 2 slots, then just the makespan for 1, 3 and 8 slots.
""",
             hint="Keep a heap of running tasks by finish time. Each step: start what you can, then advance time to the next finish and mark every task finishing at that time as done.",
             starter="""
def schedule(deps, duration, slots):
    raise NotImplementedError
""",
             solution="""
def schedule(deps, duration, slots):
    done, running, start, now = set(), [], {}, 0
    while len(done) < len(deps):
        ready = sorted((t for t in deps if t not in start and all(u in done for u in deps[t])),
                       key=lambda t: (-duration[t], t))
        while ready and len(running) < slots:
            t = ready.pop(0)
            start[t] = now
            heapq.heappush(running, (now + duration[t], t))
        now = running[0][0]
        while running and running[0][0] == now:
            done.add(heapq.heappop(running)[1])
    return [now, start]
""",
             call="[schedule(DEPS, DURATION, 2)] + [schedule(DEPS, DURATION, s)[0] for s in (1, 3, 8)]"),
        dict(title="Retries and failure propagation",
             task="""
`fails[task]` says how many attempts of that task fail before one succeeds (missing = 0). Each task may run `1 + retries` attempts. Write `run_dag(deps, fails, retries)` that walks the DAG in topological order and returns a dict task → state:
- `"success"` if it eventually succeeds,
- `"failed"` if it runs out of attempts,
- `"upstream_failed"` if any upstream is `failed` or `upstream_failed` (it never runs).

The check runs the real DAG with `retries=2` and returns the count of each state and the tasks not in `success`.
""",
             starter="""
def run_dag(deps, fails, retries):
    raise NotImplementedError


def retry_report():
    states = run_dag(DEPS, {"extract_clicks": 1, "validate_orders": 3, "stage_products": 2}, retries=2)
    counts = {s: list(states.values()).count(s) for s in sorted(set(states.values()))}
    return [counts, sorted(t for t, s in states.items() if s != "success")]
""",
             solution="""
def run_dag(deps, fails, retries):
    state = {}
    for t in topo_order(deps):
        if any(state[u] != "success" for u in deps[t]):
            state[t] = "upstream_failed"
        else:
            state[t] = "success" if fails.get(t, 0) <= retries else "failed"
    return state


def retry_report():
    states = run_dag(DEPS, {"extract_clicks": 1, "validate_orders": 3, "stage_products": 2}, retries=2)
    counts = {s: list(states.values()).count(s) for s in sorted(set(states.values()))}
    return [counts, sorted(t for t, s in states.items() if s != "success")]
""",
             call="retry_report()"),
        dict(title="Plan a backfill",
             task="""
The pipeline was paused for a while. Write `backfill(start, end, succeeded, max_active)` that lists every daily run date from `start` to `end` (inclusive, `"YYYY-MM-DD"`) **not** in `succeeded`, oldest first, then groups them into waves of at most `max_active` runs at a time (Airflow's `max_active_runs`). Return `[dates to run, number of waves, the first wave]`.
""",
             starter="""
def backfill(start, end, succeeded, max_active):
    raise NotImplementedError
""",
             solution="""
def backfill(start, end, succeeded, max_active):
    todo = [d for d in pd.date_range(start, end).strftime("%Y-%m-%d") if d not in set(succeeded)]
    waves = [todo[i:i + max_active] for i in range(0, len(todo), max_active)]
    return [todo, len(waves), waves[0] if waves else []]
""",
             call="backfill('2026-09-20', '2026-10-02', ['2026-09-20', '2026-09-21', '2026-09-25', '2026-10-01'], 3)",
             after="Backfills are only safe if every task is **idempotent** for its date — it overwrites that date's partition instead of appending — and reads data *for* that date, not 'today'."),
        dict(title="Why is it late? The SLA report",
             task="""
Use the 30 days in `runs`. Write `sla_report(runs, sla)` returning a dict:
- `missed_days`: dates (sorted) where the pipeline's last task ended after `sla`,
- `p50_finish`, `p90_finish`: percentiles of the daily finish minute (round to 1),
- `culprit`: the task whose average duration grew the most between the first 7 days and the last 7 days,
- `growth_min`: that growth in minutes (round to 1).
""",
             hint="Daily finish = `groupby('run_date')['end_min'].max()`. Duration = end − start.",
             starter="""
def sla_report(runs, sla):
    raise NotImplementedError
""",
             solution="""
def sla_report(runs, sla):
    finish = runs.groupby("run_date")["end_min"].max()
    r = runs.assign(dur=runs["end_min"] - runs["start_min"])
    days = sorted(r["run_date"].unique())
    first = r[r["run_date"].isin(days[:7])].groupby("task_id")["dur"].mean()
    last = r[r["run_date"].isin(days[-7:])].groupby("task_id")["dur"].mean()
    growth = (last - first).sort_values(ascending=False)
    return {"missed_days": sorted(finish[finish > sla].index), "p50_finish": round(finish.quantile(0.5), 1),
            "p90_finish": round(finish.quantile(0.9), 1), "culprit": growth.index[0], "growth_min": round(growth.iloc[0], 1)}
""",
             call="sla_report(runs, SLA)",
             after="`transform_orders` grows as the order history grows — a classic sign of a full rebuild that should become **incremental** (process only new partitions). The two one-off spikes on other days are a different problem: a slow source, worth an alert, not a redesign."),
        dict(title="Trigger on data, not on the clock",
             task="""
Instead of running at a fixed time, a DAG can run when the **datasets** it reads are updated (Airflow Datasets, Dagster assets). Write `dataset_runs(updates, needs)`: `updates` is a time-ordered list of `[minute, dataset]`; the downstream DAG runs as soon as **every** dataset in `needs` has been updated since its previous run (or since the start). Return the list of minutes it runs at.
""",
             starter="""
def dataset_runs(updates, needs):
    raise NotImplementedError
""",
             solution="""
def dataset_runs(updates, needs):
    fresh, out = set(), []
    for minute, ds in updates:
        if ds in needs:
            fresh.add(ds)
        if fresh >= set(needs):
            out.append(minute)
            fresh = set()
    return out
""",
             call="dataset_runs([[310, 'orders'], [325, 'clicks'], [330, 'orders'], [400, 'customers'], [410, 'clicks'], [455, 'orders'], [470, 'clicks'], [500, 'orders']], ['orders', 'clicks'])"),
    ],
    extra=[
        ("## See it\n\nDaily finish time against the 07:00 SLA.",
         """
try:
    import matplotlib.pyplot as plt
    finish = runs.groupby("run_date")["end_min"].max()
    plt.figure(figsize=(9, 3))
    plt.plot(range(1, len(finish) + 1), finish.values, marker="o")
    plt.axhline(SLA, color="red", linestyle="--", label="SLA 07:00")
    plt.xlabel("day of October"); plt.ylabel("finish (minutes after midnight)"); plt.legend(); plt.tight_layout(); plt.show()
except Exception as e:
    print(e)
"""),
        ("## The same pipeline in Airflow\n\nOnce the ideas are clear, this is what you'd write. Retries, dependencies, catchup and an SLA are all one line each.",
         None),
        ("""```python
from datetime import datetime, timedelta
from airflow.decorators import dag, task

@dag(schedule="0 5 * * *", start_date=datetime(2026, 10, 1), catchup=True, max_active_runs=3,
     default_args={"retries": 2, "retry_delay": timedelta(minutes=5), "retry_exponential_backoff": True})
def daily_pipeline():
    @task
    def extract_orders(ds=None): ...          # writes orders/date={ds}/ — idempotent per date
    @task
    def validate_orders(ds=None): ...
    @task(execution_timeout=timedelta(minutes=45))
    def transform_orders(ds=None): ...        # incremental: only the {ds} partition
    @task
    def build_marts(ds=None): ...
    extract_orders() >> validate_orders() >> transform_orders() >> build_marts()

daily_pipeline()
```""", None),
    ],
    present="""
Write a short **incident-style report** for your manager:

1. **Symptom:** the dashboard is late — how often (your missed days and p90 finish).
2. **Cause:** the critical path, the culprit task and its growth, with the chart.
3. **Fix:** make `transform_orders` incremental; add more slots only if your schedule simulation shows it helps.
4. **Safety:** retries, idempotent tasks, and how you'd backfill after the fix.
""",
    resume=[
        "Built an orchestration engine (DAG parsing, cycle detection, worker-limited scheduling, retries with upstream_failed propagation, backfills, dataset triggers) to model a 14-task daily pipeline.",
        "Diagnosed SLA misses on N of 30 days from run history: found the critical path and a task whose runtime grew by N minutes, and recommended an incremental rebuild.",
        "Showed with a scheduling simulation that adding workers beyond N slots doesn't shorten the run (critical path = N minutes).",
    ],
    interview=[
        "What is a DAG, and how does a scheduler decide what to run next?",
        "What is the critical path, and why does it matter when you're asked to make a pipeline faster?",
        "Explain retries, `upstream_failed` and why tasks must be idempotent.",
        "What does `catchup` do? How do you safely backfill three months?",
        "Your pipeline misses its SLA two days a week. Walk me through how you'd investigate.",
        "Time-based vs data-aware (dataset) scheduling: when would you use each?",
        "What should not be done inside an Airflow task (or at DAG parse time)?",
        "How would you alert on a late pipeline before the business notices?",
    ],
    extensions=[
        "Install Airflow locally (`pip install apache-airflow` or the official Docker Compose) and port the DAG with real retries, SLAs and catchup.",
        "Rebuild it in **Dagster** as software-defined assets and compare the two models.",
        "Add task pools (e.g. at most 2 tasks hitting the source database) to your scheduler.",
        "Make `transform_orders` incremental in the warehouse project and measure the run time.",
        "Emit run metrics (duration, state) to a table and build a small SLA dashboard.",
    ],
)
