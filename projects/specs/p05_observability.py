import numpy as np
import pandas as pd

BASE = {"orders": 52000, "customers": 2400, "payments": 47000, "clicks": 910000, "products": 120}
WEEKEND = {"orders": 0.62, "customers": 0.8, "payments": 0.6, "clicks": 0.7, "products": 1.0}
COLUMNS = {"orders": "order_id,customer_id,amount,status,created_at",
           "customers": "customer_id,email,city,segment,created_at",
           "payments": "payment_id,order_id,amount,method,currency,paid_at",
           "clicks": "event_id,user_id,page,event_time",
           "products": "product_id,category,price"}
EDGES = [("orders", "stg_orders"), ("customers", "stg_customers"), ("payments", "stg_payments"),
         ("clicks", "stg_clicks"), ("products", "stg_products"),
         ("stg_orders", "fct_sales"), ("stg_customers", "fct_sales"), ("stg_products", "fct_sales"),
         ("stg_payments", "fct_payments"), ("stg_orders", "fct_payments"), ("stg_clicks", "fct_sessions"),
         ("fct_sales", "dash_revenue"), ("fct_sales", "dash_growth"), ("fct_sessions", "dash_growth"),
         ("fct_payments", "dash_finance"), ("fct_sales", "ml_churn_features")]


def make_data(rng):
    rows = []
    for day in range(45):
        date = pd.Timestamp("2026-09-01") + pd.Timedelta(days=day)
        weekend = date.dayofweek >= 5
        for t, base in BASE.items():
            n = base * (1 + 0.004 * day) * (WEEKEND[t] if weekend else 1) * rng.normal(1, 0.03)
            finished = rng.normal(330, 12)
            null_rate = abs(rng.normal(0.002, 0.0008))
            cols = COLUMNS[t]
            if t == "orders" and day == 40:
                n *= 0.55
            if t == "clicks" and day in (41, 42):
                finished = 470 + 25 * (day - 41)
            if t == "customers" and day == 43:
                null_rate = 0.21
            if t == "payments" and day >= 44:
                cols = "payment_id,order_id,amount,method,paid_at,psp_ref"
            rows.append((date.strftime("%Y-%m-%d"), t, int(n), round(finished, 1), round(null_rate, 4), cols))
    loads = pd.DataFrame(rows, columns=["load_date", "table", "rows", "finished_min", "key_null_rate", "columns"])
    return {"obs_loads.csv": loads, "obs_lineage.csv": pd.DataFrame(EDGES, columns=["upstream", "downstream"])}


PROJECT = dict(
    slug="data-observability",
    title="Data Observability: Catch Bad Data Before the Business Does",
    role="Data Engineer / Data Reliability Engineer",
    level="Intermediate",
    hours="6–8",
    prereq="Data Quality & Observability, Pipeline Patterns, Data Modelling, Advanced SQL",
    summary="Build the monitors behind a data observability tool: freshness, volume anomalies with and without weekly seasonality, null-rate spikes, schema drift, lineage-based impact analysis and alert grouping by root cause.",
    skills=["freshness SLAs", "volume anomaly detection", "seasonality", "null-rate monitors", "schema drift", "lineage", "impact analysis", "alert routing"],
    brief="""
**The situation.** Last quarter the finance dashboard showed revenue down 40% for a day. It was a broken load, not a business problem — but the CFO found it before the data team did. Your manager wants that never to happen again.

You have 45 days of **load metadata** for five source tables (row counts, finish times, null rates, column lists) and the **lineage** graph from sources to dashboards. Build the monitors that tools like Monte Carlo, Soda, Great Expectations and dbt tests provide, tune them so they don't cry wolf every weekend, and turn a flood of alerts into a short list of incidents with the dashboards they affect.
""",
    deliverable="freshness, volume (naive and seasonal), null-rate and schema-drift monitors over 45 days of loads, a lineage impact analysis, and an incident list grouped by root cause.",
    data_notes="""
**obs_loads.csv** — one row per table per day (1 Sep – 15 Oct 2026): `load_date, table, rows, finished_min` (minutes after midnight the load finished), `key_null_rate` (share of NULLs in the table's key business column) and `columns` (comma-separated column list).

**obs_lineage.csv** — edges `upstream → downstream` from the 5 sources, through staging and fact tables, to dashboards (`dash_…`) and an ML feature table.

The loads should finish by **06:30 (390)**. Something goes wrong in the last week — your monitors will find out what.
""",
    setup="""
loads = load("obs_loads.csv")
lineage = load("obs_lineage.csv")
DEADLINE = 390
""",
    milestones=[
        dict(title="Freshness: is the data on time?",
             task="""
Write `late_loads(loads, deadline)` returning the loads that finished after the deadline as a sorted list of `[load_date, table, minutes_late]` (minutes late rounded to 1).
""",
             starter="""
def late_loads(loads, deadline):
    raise NotImplementedError
""",
             solution="""
def late_loads(loads, deadline):
    late = loads[loads["finished_min"] > deadline]
    return sorted([d, t, round(m - deadline, 1)] for d, t, m in zip(late["load_date"], late["table"], late["finished_min"]))
""",
             call="late_loads(loads, DEADLINE)"),
        dict(title="Volume: a naive anomaly detector",
             task="""
Write `volume_naive(loads, window=14, z=3)`: for each table and each day **after the first `window` days**, compare `rows` with the mean and standard deviation of the previous `window` days. Flag the day if `|rows − mean| > z × std`. Return a sorted list of `[load_date, table]` flags.
""",
             hint="Per table: `s.shift(1).rolling(window)` gives stats of the previous days only, so today never judges itself.",
             starter="""
def volume_naive(loads, window=14, z=3):
    raise NotImplementedError
""",
             solution="""
def volume_naive(loads, window=14, z=3):
    flags = []
    for t, g in loads.sort_values("load_date").groupby("table"):
        prev = g["rows"].shift(1).rolling(window)
        mean, std = prev.mean(), prev.std()
        bad = (g["rows"] - mean).abs() > z * std
        flags += [[d, t] for d in g.loc[bad, "load_date"]]
    return sorted(flags)
""",
             call="[volume_naive(loads), ['2026-10-11', 'orders'] in volume_naive(loads)]",
             after="Look at what it found — and what it **missed**. Orders, payments and clicks drop every weekend, so the rolling standard deviation is huge, and the real 45% drop in orders on 11 October hides inside it. Meanwhile it flags small wobbles in the tiny `products` table. A monitor that misses real incidents and raises noise gets ignored. Fix that next."),
        dict(title="Volume: respect the weekly pattern",
             task="""
Compare each day with the **same weekday** in the previous 4 weeks instead. Write `volume_seasonal(loads, weeks=4, tolerance=0.25)`: for each table and day with 4 earlier same-weekday loads, flag it if `rows` differs from their **median** by more than `tolerance` (25%). Return a sorted list of `[load_date, table, pct_change]` (pct change vs the median, rounded to 1).
""",
             hint="Add a weekday column; within each (table, weekday) group sorted by date, `shift(1).rolling(weeks).median()`.",
             starter="""
def volume_seasonal(loads, weeks=4, tolerance=0.25):
    raise NotImplementedError
""",
             solution="""
def volume_seasonal(loads, weeks=4, tolerance=0.25):
    d = loads.assign(wd=pd.to_datetime(loads["load_date"]).dt.dayofweek).sort_values("load_date")
    d["baseline"] = d.groupby(["table", "wd"])["rows"].transform(lambda s: s.shift(1).rolling(weeks).median())
    d["pct"] = (d["rows"] / d["baseline"] - 1) * 100
    bad = d[d["baseline"].notna() & (d["pct"].abs() > tolerance * 100)]
    return sorted([r.load_date, r.table, round(r.pct, 1)] for r in bad.itertuples())
""",
             call="volume_seasonal(loads)"),
        dict(title="Null-rate spikes",
             task="""
Write `null_spikes(loads, window=14)`: flag a load if its `key_null_rate` is above **both** 0.01 (1%) and 3 × the median of that table's previous `window` days. Return a sorted list of `[load_date, table, key_null_rate]`.
""",
             starter="""
def null_spikes(loads, window=14):
    raise NotImplementedError
""",
             solution="""
def null_spikes(loads, window=14):
    out = []
    for t, g in loads.sort_values("load_date").groupby("table"):
        med = g["key_null_rate"].shift(1).rolling(window).median()
        bad = (g["key_null_rate"] > 0.01) & (g["key_null_rate"] > 3 * med)
        out += [[d, t, r] for d, r in zip(g.loc[bad, "load_date"], g.loc[bad, "key_null_rate"])]
    return sorted(out)
""",
             call="null_spikes(loads)"),
        dict(title="Schema drift",
             task="""
Write `schema_changes(loads)` comparing each table's `columns` with its previous day's. For every change, return `[load_date, table, added columns (sorted list), removed columns (sorted list)]`, sorted.
""",
             starter="""
def schema_changes(loads):
    raise NotImplementedError
""",
             solution="""
def schema_changes(loads):
    out = []
    for t, g in loads.sort_values("load_date").groupby("table"):
        prev = None
        for d, cols in zip(g["load_date"], g["columns"]):
            now = set(cols.split(","))
            if prev is not None and now != prev:
                out.append([d, t, sorted(now - prev), sorted(prev - now)])
            prev = now
    return sorted(out)
""",
             call="schema_changes(loads)",
             after="`currency` was dropped from payments. Every downstream model that sums amounts by currency is now wrong — which is exactly why the next milestone matters."),
        dict(title="Who is affected? Lineage impact",
             task="""
Write `impact(lineage, broken)` returning every asset **downstream** of any table in `broken` (not including the broken tables themselves), as a dict: `{"assets": sorted list, "dashboards": sorted list of those starting with "dash_"}`.

The check asks for each source that had a problem in the last week.
""",
             hint="Build an adjacency list from the edges and do a breadth-first search.",
             starter="""
def impact(lineage, broken):
    raise NotImplementedError
""",
             solution="""
from collections import defaultdict, deque


def impact(lineage, broken):
    down = defaultdict(list)
    for u, d in zip(lineage["upstream"], lineage["downstream"]):
        down[u].append(d)
    seen, queue = set(), deque(broken)
    while queue:
        for nxt in down[queue.popleft()]:
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    seen -= set(broken)
    return {"assets": sorted(seen), "dashboards": sorted(a for a in seen if a.startswith("dash_"))}
""",
             call="[impact(lineage, [t]) for t in ('orders', 'clicks', 'customers', 'payments')]"),
        dict(title="From alerts to incidents",
             task="""
Combine everything into one list of **incidents** — one per source table per day — so on-call gets a short page instead of a flood. Write `incidents(loads, lineage)` that collects, per `(load_date, table)`, the names of the checks that fired: `"freshness"` (late load), `"volume"` (seasonal), `"nulls"`, `"schema"`. Return a list sorted by date then table of dicts `{"date", "table", "checks" (sorted), "dashboards"}` where `dashboards` comes from `impact`.
""",
             starter="""
def incidents(loads, lineage):
    raise NotImplementedError
""",
             solution="""
def incidents(loads, lineage):
    found = defaultdict(set)
    for d, t, _ in late_loads(loads, DEADLINE):
        found[d, t].add("freshness")
    for d, t, _ in volume_seasonal(loads):
        found[d, t].add("volume")
    for d, t, _ in null_spikes(loads):
        found[d, t].add("nulls")
    for d, t, _, _ in schema_changes(loads):
        found[d, t].add("schema")
    return [{"date": d, "table": t, "checks": sorted(c), "dashboards": impact(lineage, [t])["dashboards"]}
            for (d, t), c in sorted(found.items())]
""",
             call="incidents(loads, lineage)"),
    ],
    extra=[
        ("## See it\n\nOrders per day, with the weekly pattern and the bad load.",
         """
try:
    import matplotlib.pyplot as plt
    o = loads[loads["table"] == "orders"]
    plt.figure(figsize=(9, 3))
    plt.plot(pd.to_datetime(o["load_date"]), o["rows"], marker=".")
    plt.title("orders: rows per daily load"); plt.tight_layout(); plt.show()
except Exception as e:
    print(e)
"""),
    ],
    present="""
Write the **observability runbook** for your team:

1. **Monitors:** each check, its rule and threshold, and why (show the naive vs seasonal volume results).
2. **This week's incidents:** your incident list, with the affected dashboards.
3. **Response:** who gets paged for what, and what "stop the line" means (block downstream models when a source check fails).
4. **Prevention:** contracts with source teams for schema changes.
""",
    resume=[
        "Built data observability monitors (freshness, seasonal volume anomalies, null-rate spikes, schema drift) over 45 days of load metadata for 5 sources, catching all N injected incidents.",
        "Replaced a rolling z-score (which missed a 41% drop in orders and raised false alarms) with a same-weekday median baseline that caught the drop with no false alarms.",
        "Added lineage-based impact analysis and grouped alerts into N incidents with the affected dashboards, so on-call gets one page per root cause.",
    ],
    interview=[
        "What are the main pillars of data observability?",
        "Your volume monitor missed a real drop because of weekly seasonality. How do you fix it?",
        "How do you choose thresholds for anomaly detection on data?",
        "A source team drops a column. How should the pipeline react, and how do you prevent it next time?",
        "How do you use lineage during an incident?",
        "What's the difference between data tests (dbt, Great Expectations) and observability monitors?",
        "How do you avoid alert fatigue?",
        "Describe a data contract. What would you put in one?",
    ],
    extensions=[
        "Write the same checks as **dbt tests** and **Great Expectations** or **Soda** suites against a real database.",
        "Store monitor results in a table and build a small 'data health' dashboard.",
        "Read lineage automatically from dbt's `manifest.json` instead of a CSV.",
        "Add a circuit breaker: when a source check fails, skip downstream Airflow tasks and mark them `upstream_failed`.",
        "Use a forecasting model (e.g. Prophet or seasonal decomposition) for volume baselines and compare with the median rule.",
    ],
)
