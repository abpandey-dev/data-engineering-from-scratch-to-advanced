import numpy as np
import pandas as pd

PLANS = ["basic", "plus", "pro"]


def make_data(rng):
    state, next_id = {}, 1
    for _ in range(300):
        state[f"A{next_id:04d}"] = (rng.choice(PLANS).item(), float(np.round(rng.uniform(0, 5000), 2)))
        next_id += 1
    events, snapshot = [], None
    for lsn in range(901, 1601):
        r = rng.random()
        if r < 0.2 or not state:
            key = f"A{next_id:04d}"
            next_id += 1
            row = (rng.choice(PLANS).item(), float(np.round(rng.uniform(0, 5000), 2)))
            state[key] = row
            events.append((lsn, "c", key, *row))
        elif r < 0.9:
            key = rng.choice(sorted(state)).item()
            plan, bal = state[key]
            if rng.random() < 0.3:
                plan = rng.choice(PLANS).item()
            bal = float(np.round(max(0.0, bal + rng.normal(0, 400)), 2))
            state[key] = (plan, bal)
            events.append((lsn, "u", key, plan, bal))
        else:
            key = rng.choice(sorted(state)).item()
            del state[key]
            events.append((lsn, "d", key, None, None))
        if lsn == 1000:
            snapshot = pd.DataFrame([(k, *v) for k, v in sorted(state.items())], columns=["account_id", "plan", "balance"])
    source = pd.DataFrame([(k, *v) for k, v in sorted(state.items())], columns=["account_id", "plan", "balance"])
    ev = pd.DataFrame(events, columns=["lsn", "op", "account_id", "plan", "balance"])
    ev = ev[ev["lsn"] > 950].reset_index(drop=True)
    dupes = ev.sample(frac=0.06, random_state=3)
    ev = pd.concat([ev, dupes], ignore_index=True)
    ev["arrival"] = ev["lsn"] + rng.normal(0, 4, len(ev)) + np.where(ev.index >= len(ev) - len(dupes), rng.uniform(5, 60, len(ev)), 0)
    ev = ev.sort_values("arrival").drop(columns="arrival").reset_index(drop=True)
    ev.insert(0, "offset", range(len(ev)))
    return {"cdc_snapshot_lsn1000.csv": snapshot, "cdc_events.csv": ev, "cdc_source_final.csv": source}


PROJECT = dict(
    slug="cdc-to-lake",
    title="Change Data Capture Into a Lakehouse Table",
    role="Data Engineer / Platform Engineer",
    level="Advanced",
    hours="8–10",
    prereq="Pipeline Patterns, Distributed Systems, Kafka & Messaging, Lakehouse & Table Formats, Data Quality",
    summary="Replicate a live database table into a lake from its change stream: handle the snapshot hand-off, duplicate and out-of-order events, upserts and deletes, prove the copy matches the source, add time travel, plan compaction and classify schema changes.",
    skills=["CDC", "Debezium-style events", "log sequence numbers", "upserts and deletes", "reconciliation", "time travel", "compaction", "schema evolution"],
    brief="""
**The situation.** The product's `accounts` table lives in PostgreSQL. Analytics needs a copy in the lake that is **minutes** behind, not a day. Nightly full exports are too slow and too heavy, so the platform team set up **change data capture (CDC)**: every insert, update and delete is read from the database log and published to Kafka, the way Debezium does.

Your job is the consumer: turn the change stream into a correct lake table. It sounds simple until you meet the real stream — it **starts before** the snapshot you were given, Kafka delivers some events **twice**, and they **arrive out of order**. A naive consumer produces a table that looks fine and is quietly wrong.

Everything runs in pandas. The same logic is what a Spark job does with `MERGE INTO` on Iceberg, Delta or Hudi.
""",
    deliverable="a stream profile, a dedupe-and-order step that respects the snapshot hand-off, an upsert/delete apply function, a reconciliation report proving the lake matches the source (and showing why a naive consumer doesn't), time travel by LSN, a compaction plan and a schema-change classifier.",
    data_notes="""
**cdc_snapshot_lsn1000.csv** — the initial bulk copy of `accounts` (`account_id, plan, balance`), taken when the database log was at **LSN 1000**.

**cdc_events.csv** — the change stream as it arrived from Kafka: `offset` (arrival order), `lsn` (the log sequence number — the true order of changes in the database), `op` (`c` create, `u` update, `d` delete), `account_id`, and the row's values after the change (`plan, balance`; empty for deletes). It starts a little **before** LSN 1000 and contains redelivered duplicates.

**cdc_source_final.csv** — the real table in PostgreSQL after the last event, for reconciliation. (In real life you'd query the source for counts and checksums.)
""",
    setup="""
snapshot = load("cdc_snapshot_lsn1000.csv")
events = load("cdc_events.csv")
source = load("cdc_source_final.csv")
SNAPSHOT_LSN = 1000


def naive_apply(snap, evs):
    \"\"\"What a first attempt does: apply events in arrival order, no dedupe, ignore the snapshot LSN.\"\"\"
    table = {r.account_id: (r.plan, r.balance) for r in snap.itertuples()}
    for e in evs.sort_values("offset").itertuples():
        if e.op == "d":
            table.pop(e.account_id, None)
        else:
            table[e.account_id] = (e.plan, e.balance)
    return pd.DataFrame([(k, *v) for k, v in sorted(table.items())], columns=["account_id", "plan", "balance"])


def lake_table():
    return apply_changes(snapshot, prepare(events, SNAPSHOT_LSN))
""",
    milestones=[
        dict(title="Profile the change stream",
             task="""
Write `stream_profile(evs)` returning a dict:
- `events`: number of rows,
- `ops`: count per `op` as a dict (e.g. `{"c": …, "d": …, "u": …}`),
- `duplicate_lsns`: rows that repeat an LSN already present (rows minus distinct LSNs),
- `before_snapshot`: rows with `lsn <= SNAPSHOT_LSN` (already inside the snapshot),
- `out_of_order`: in arrival (`offset`) order, how many events have an LSN **lower** than the highest LSN seen before them.
""",
             hint="For out-of-order: sort by `offset`, then compare each `lsn` with `cummax()` of the previous rows (`.shift()`).",
             starter="""
def stream_profile(evs):
    raise NotImplementedError
""",
             solution="""
def stream_profile(evs):
    arrived = evs.sort_values("offset")["lsn"]
    seen_max = arrived.cummax().shift(fill_value=-1)
    return {"events": len(evs),
            "ops": evs["op"].value_counts().sort_index().to_dict(),
            "duplicate_lsns": len(evs) - evs["lsn"].nunique(),
            "before_snapshot": int((evs["lsn"] <= SNAPSHOT_LSN).sum()),
            "out_of_order": int((arrived < seen_max).sum())}
""",
             call="stream_profile(events)"),
        dict(title="Dedupe, order and hand off from the snapshot",
             task="""
Write `prepare(evs, snapshot_lsn)` returning the events to apply:
1. drop exact redeliveries (keep one row per `lsn`),
2. drop events with `lsn <= snapshot_lsn` — the snapshot already contains them; applying them again would **roll rows back**,
3. sort by `lsn` (the database's order, not Kafka's arrival order), with a fresh index.
""",
             starter="""
def prepare(evs, snapshot_lsn):
    raise NotImplementedError
""",
             solution="""
def prepare(evs, snapshot_lsn):
    out = evs.drop_duplicates("lsn")
    out = out[out["lsn"] > snapshot_lsn]
    return out.sort_values("lsn").reset_index(drop=True)
""",
             call="[len(prepare(events, SNAPSHOT_LSN)), int(prepare(events, SNAPSHOT_LSN)['lsn'].iloc[0]), int(prepare(events, SNAPSHOT_LSN)['lsn'].iloc[-1]), bool(prepare(events, SNAPSHOT_LSN)['lsn'].is_monotonic_increasing)]"),
        dict(title="Apply upserts and deletes",
             task="""
Write `apply_changes(snap, evs)` that starts from the snapshot and applies the prepared events in order:
- `c` and `u` → **upsert** the row (insert if new, replace if present) — treat an update for a missing key as an insert, since streams can't be trusted to be perfect;
- `d` → delete the key if present.

Return the table as a DataFrame (`account_id, plan, balance`) sorted by `account_id` with a fresh index. This is exactly what `MERGE INTO … WHEN MATCHED … WHEN NOT MATCHED …` does.
""",
             hint="A dict keyed by `account_id` makes upserts and deletes O(1). Build the DataFrame at the end.",
             starter="""
def apply_changes(snap, evs):
    raise NotImplementedError
""",
             solution="""
def apply_changes(snap, evs):
    table = {r.account_id: (r.plan, r.balance) for r in snap.itertuples()}
    for e in evs.itertuples():
        if e.op == "d":
            table.pop(e.account_id, None)
        else:
            table[e.account_id] = (e.plan, e.balance)
    return pd.DataFrame([(k, *v) for k, v in sorted(table.items())], columns=["account_id", "plan", "balance"])
""",
             call="[len(lake_table()), round(lake_table()['balance'].sum(), 2), lake_table()['plan'].value_counts().sort_index().to_dict()]"),
        dict(title="Prove it: reconcile with the source",
             task="""
"Looks right" isn't proof. Write `reconcile(lake, src)` returning a dict:
- `missing_in_lake`: keys in the source but not the lake,
- `extra_in_lake`: keys in the lake but not the source (usually missed deletes),
- `mismatched`: keys in both whose `plan` differs or whose `balance` differs by more than 0.005.

The check reconciles **your** lake and the **naive** consumer's table (`naive_apply(snapshot, events)`) against the source.
""",
             starter="""
def reconcile(lake, src):
    raise NotImplementedError
""",
             solution="""
def reconcile(lake, src):
    m = src.merge(lake, on="account_id", how="outer", suffixes=("_src", "_lake"), indicator=True)
    both = m[m["_merge"] == "both"]
    bad = (both["plan_src"] != both["plan_lake"]) | ((both["balance_src"] - both["balance_lake"]).abs() > 0.005)
    return {"missing_in_lake": int((m["_merge"] == "left_only").sum()),
            "extra_in_lake": int((m["_merge"] == "right_only").sum()),
            "mismatched": int(bad.sum())}
""",
             call="[reconcile(lake_table(), source), reconcile(naive_apply(snapshot, events), source)]",
             after="Your lake should reconcile perfectly while the naive one doesn't. In production you'd run this as a scheduled check using row counts and checksums per key range, rather than full copies."),
        dict(title="Time travel",
             task="""
Lake table formats keep old versions so you can query the table **as it was**. Write `as_of(lsn)` returning the table's state after all changes up to and including that LSN (it must equal the snapshot at LSN 1000).

The check returns the row count and total balance at LSNs 1000, 1200, 1400 and 1600, and whether `as_of(1000)` equals the snapshot.
""",
             starter="""
def as_of(lsn):
    raise NotImplementedError
""",
             solution="""
def as_of(lsn):
    ready = prepare(events, SNAPSHOT_LSN)
    return apply_changes(snapshot, ready[ready["lsn"] <= lsn])
""",
             call="[[len(as_of(l)), round(as_of(l)['balance'].sum(), 2)] for l in (1000, 1200, 1400, 1600)] + [as_of(1000).equals(snapshot)]"),
        dict(title="Plan the compaction",
             task="""
Streaming writes create many small files, and readers slow down opening them. Compaction rewrites them into files near a target size. Given file sizes in MB, write `compaction_plan(sizes, target)` using **first-fit decreasing**: sort sizes from largest, put each into the first output file with room (sum ≤ `target`), else start a new file. Files already ≥ `target` are left alone and not counted as outputs.

Return `[files before, files after (outputs + untouched), the output file sizes sorted descending]`.
""",
             starter="""
def compaction_plan(sizes, target):
    raise NotImplementedError


SMALL_FILES = [3, 12, 7, 140, 1, 28, 64, 9, 15, 2, 33, 5, 128, 40, 11, 6, 22, 4, 90, 18]
""",
             solution="""
def compaction_plan(sizes, target):
    big = [s for s in sizes if s >= target]
    bins = []
    for s in sorted((s for s in sizes if s < target), reverse=True):
        for i, b in enumerate(bins):
            if b + s <= target:
                bins[i] += s
                break
        else:
            bins.append(s)
    return [len(sizes), len(bins) + len(big), sorted(bins, reverse=True)]


SMALL_FILES = [3, 12, 7, 140, 1, 28, 64, 9, 15, 2, 33, 5, 128, 40, 11, 6, 22, 4, 90, 18]
""",
             call="compaction_plan(SMALL_FILES, 128)"),
        dict(title="Classify schema changes",
             task="""
The source team will change the table. Some changes are safe to apply automatically, others must stop the pipeline. Write `classify_schema(old, new)` (dicts of column → type) returning a dict of column → one of:
- `"added"` (safe — new nullable column),
- `"removed"` (breaking — downstream queries fail),
- `"widened"` (safe — `int`→`bigint`, `int`→`float`, `float`→`double`, `bigint`→`double`),
- `"changed"` (breaking — any other type change).

Unchanged columns are left out. Return the dict sorted by column name.
""",
             starter="""
WIDENING = {("int", "bigint"), ("int", "float"), ("float", "double"), ("bigint", "double")}


def classify_schema(old, new):
    raise NotImplementedError
""",
             solution="""
WIDENING = {("int", "bigint"), ("int", "float"), ("float", "double"), ("bigint", "double")}


def classify_schema(old, new):
    out = {}
    for col in sorted(old.keys() | new.keys()):
        if col not in old:
            out[col] = "added"
        elif col not in new:
            out[col] = "removed"
        elif old[col] != new[col]:
            out[col] = "widened" if (old[col], new[col]) in WIDENING else "changed"
    return out
""",
             call="classify_schema({'account_id': 'string', 'plan': 'string', 'balance': 'float', 'visits': 'int', 'legacy_flag': 'bool', 'zip': 'int'}, {'account_id': 'string', 'plan': 'string', 'balance': 'double', 'visits': 'bigint', 'region': 'string', 'zip': 'string'})"),
    ],
    present="""
Write a short **design note** for the CDC pipeline:

1. **Flow:** PostgreSQL → Debezium → Kafka → your consumer → lake table. Draw it.
2. **Correctness rules:** the snapshot hand-off by LSN, dedupe by LSN, ordering by LSN per key, upserts and deletes — and the naive consumer's reconciliation numbers as evidence of why each rule exists.
3. **Operations:** how often you compact, how long you keep time-travel versions, and which schema changes stop the pipeline.
4. **Monitoring:** lag (newest source LSN minus applied LSN), reconciliation results, and alert thresholds.
""",
    resume=[
        "Built a CDC consumer that replicates a PostgreSQL table into a lake with upserts and deletes, handling snapshot hand-off, N redelivered events and N out-of-order arrivals by ordering and deduplicating on LSN.",
        "Proved correctness with key-level reconciliation against the source (0 missing, 0 extra, 0 mismatched vs N mismatches for a naive consumer).",
        "Added time travel by LSN, a first-fit-decreasing compaction plan (N small files → N), and automatic schema-change classification that blocks breaking changes.",
    ],
    interview=[
        "What is CDC and why use it instead of nightly full exports?",
        "How do you hand off from an initial snapshot to the change stream without losing or double-applying changes?",
        "Kafka delivers at-least-once. How does your consumer stay correct?",
        "Why order by LSN rather than by Kafka offset or event timestamp?",
        "How are deletes represented in a CDC stream, and what happens downstream if you ignore them?",
        "How would you implement this with Spark and Iceberg or Delta? What does MERGE INTO do?",
        "Why does compaction matter, and what are the trade-offs of compacting often?",
        "The source team renames a column. What should your pipeline do?",
        "A user asks to be deleted (GDPR). How do you remove them from a table with time travel?",
    ],
    extensions=[
        "Run the real thing with **Docker Compose**: PostgreSQL + Debezium + Kafka, and write the consumer in Python with `confluent-kafka`.",
        "Write the table with **Spark** and `MERGE INTO` on **Iceberg** or **Delta**, then try time travel and `rewrite_data_files` compaction.",
        "Add a lag metric (latest source LSN − last applied LSN) and alert when it passes a threshold.",
        "Handle multiple tables and keep foreign keys consistent across them.",
        "Implement GDPR deletes: delete the key, then expire old snapshots so it's gone from time travel too.",
    ],
)
