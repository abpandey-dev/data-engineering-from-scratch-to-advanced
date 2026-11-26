import numpy as np
import pandas as pd

NEXT = {"home": (["search", "product", "home"], [0.45, 0.35, 0.20]),
        "search": (["product", "search", "home"], [0.6, 0.25, 0.15]),
        "product": (["cart", "product", "search"], [0.35, 0.4, 0.25]),
        "cart": (["checkout", "product"], [0.55, 0.45]),
        "checkout": (["home"], [1.0])}


def make_data(rng):
    rows = []
    for u in range(1, 501):
        user = f"U{u:03d}"
        t = float(rng.uniform(0, 3000))
        for _session in range(rng.choice([1, 2], p=[0.75, 0.25])):
            page = "home"
            for _ in range(int(rng.integers(2, 14))):
                if t >= 3600:
                    break
                rows.append((user, page, round(t, 1)))
                if page == "checkout" or rng.random() < 0.08:
                    break
                choices, p = NEXT[page]
                page = rng.choice(choices, p=p).item()
                t += float(rng.uniform(4, 90))
            t += float(rng.uniform(1900, 2600))
    ev = pd.DataFrame(rows, columns=["user_id", "page", "event_time"])
    ev.insert(0, "event_id", [f"e{i:05d}" for i in range(len(ev))])
    delay = rng.exponential(2.0, len(ev))
    offline = rng.random(len(ev)) < 0.03
    delay[offline] = rng.uniform(60, 600, offline.sum())
    ev["arrival_time"] = (ev["event_time"] + delay).round(1)
    dup = ev.sample(frac=0.02, random_state=5).copy()
    dup["arrival_time"] = dup["arrival_time"] + 1.5
    ev = pd.concat([ev, dup]).sort_values(["arrival_time", "event_id"]).reset_index(drop=True)
    ev.insert(0, "offset", range(len(ev)))
    return {"clicks.csv": ev}


PROJECT = dict(
    slug="streaming-metrics",
    title="Real-Time Clickstream Metrics That Stay Correct",
    role="Data Engineer (Streaming)",
    level="Advanced",
    hours="8–10",
    prereq="Kafka & Messaging, Stream Processing, Distributed Systems, Pipeline Patterns",
    summary="Build live website metrics from a click stream: measure lateness, count tumbling windows by event time, trade latency for completeness with watermarks, sessionize users, prove exactly-once results across a crash with checkpoints, and compute a live funnel.",
    skills=["event time vs processing time", "tumbling and hopping windows", "watermarks", "late data", "sessionization", "checkpoints", "exactly-once", "funnels"],
    brief="""
**The situation.** The growth team wants a **live dashboard**: page views per minute, active sessions, top pages and the checkout funnel, updated within seconds. Clicks flow from the website and mobile app into Kafka.

Three things make this hard. Events arrive **late** (phones go offline in tunnels and send clicks minutes later). Some arrive **twice** (the app retries when it doesn't get an acknowledgement). And the processing job **crashes** sometimes — after a restart, the totals must still be right, not double-counted.

You'll build each piece in plain Python so you can see the mechanics that Flink, Spark Structured Streaming and Kafka Streams hide behind one line of config.
""",
    deliverable="a lateness profile, per-minute counts by event time, a watermark simulation with its latency/completeness trade-off, sessions per user, a crash-and-restart test proving exactly-once counts, top pages in hopping windows and a funnel report.",
    data_notes="""
**clicks.csv** — about 3,000 click events over one hour, **in the order they arrived**: `offset` (arrival order), `event_id` (unique per real click — duplicates share it), `user_id`, `page` (`home, search, product, cart, checkout`), `event_time` (seconds since 10:00, when the click happened on the device) and `arrival_time` (when it reached Kafka).
""",
    setup="""
clicks = load("clicks.csv")
WINDOW = 60


def truth_per_minute():
    \"\"\"The correct answer, computed after the fact with all data: unique clicks per event-time minute.\"\"\"
    d = clicks.drop_duplicates("event_id")
    return (d["event_time"] // WINDOW * WINDOW).astype(int).value_counts().sort_index().to_dict()
""",
    milestones=[
        dict(title="Measure the lateness",
             task="""
Write `lateness_profile(evs)` returning a dict:
- `p50`, `p95`, `max`: percentiles of `arrival_time − event_time` in seconds (use `quantile`, round to 1),
- `over_60s`: events more than 60 s late,
- `out_of_order`: in arrival order, events whose `event_time` is lower than the highest `event_time` seen before them,
- `duplicates`: rows minus distinct `event_id`s.
""",
             starter="""
def lateness_profile(evs):
    raise NotImplementedError
""",
             solution="""
def lateness_profile(evs):
    late = evs["arrival_time"] - evs["event_time"]
    t = evs.sort_values("offset")["event_time"]
    return {"p50": round(late.quantile(0.5), 1), "p95": round(late.quantile(0.95), 1), "max": round(late.max(), 1),
            "over_60s": int((late > 60).sum()),
            "out_of_order": int((t < t.cummax().shift(fill_value=-1)).sum()),
            "duplicates": len(evs) - evs["event_id"].nunique()}
""",
             call="lateness_profile(clicks)"),
        dict(title="Count by event time, not arrival time",
             task="""
A click at 10:00:59 belongs to the 10:00 minute even if it arrives at 10:03. Write `per_minute(evs)` returning `{window_start_seconds: count}` of **unique** clicks (dedupe on `event_id`) in tumbling 60-second windows by `event_time`, sorted by window.

Also write `by_arrival(evs)`: the same counts but windowed by `arrival_time` (what a naive job does). The check reports how many minutes the two disagree on, and the first five windows of yours.
""",
             starter="""
def per_minute(evs):
    raise NotImplementedError


def by_arrival(evs):
    raise NotImplementedError
""",
             solution="""
def per_minute(evs):
    d = evs.drop_duplicates("event_id")
    return (d["event_time"] // WINDOW * WINDOW).astype(int).value_counts().sort_index().to_dict()


def by_arrival(evs):
    d = evs.drop_duplicates("event_id")
    return (d["arrival_time"] // WINDOW * WINDOW).astype(int).value_counts().sort_index().to_dict()
""",
             call="[sum(per_minute(clicks).get(w, 0) != by_arrival(clicks).get(w, 0) for w in per_minute(clicks).keys() | by_arrival(clicks).keys()), list(per_minute(clicks).items())[:5]]"),
        dict(title="Watermarks: how long do you wait?",
             task="""
A streaming job can't wait forever for late clicks. It tracks a **watermark** = highest `event_time` seen so far − `allowed_lateness`. When the watermark passes a window's end, the window is **emitted** and closed; clicks for closed windows are **dropped** as too late.

Write `stream_windows(evs, allowed_lateness)` that processes events in arrival order (`offset`), skips duplicate `event_id`s, counts each event into its 60 s window unless that window is already closed (then count it as dropped), and closes every window whose end ≤ watermark after each event. At the end of the stream, close the remaining windows. Return `{"dropped": …, "wrong_windows": …}` where `wrong_windows` is how many emitted windows differ from `truth_per_minute()`.

The check tries 5 s, 60 s and 600 s of allowed lateness.
""",
             hint="Keep `counts` (open windows), `emitted` (closed windows) and `max_t`. A window starting at `w` ends at `w + WINDOW`.",
             starter="""
def stream_windows(evs, allowed_lateness):
    raise NotImplementedError
""",
             solution="""
def stream_windows(evs, allowed_lateness):
    seen, counts, emitted, dropped, max_t = set(), {}, {}, 0, -1.0
    for e in evs.sort_values("offset").itertuples():
        if e.event_id in seen:
            continue
        seen.add(e.event_id)
        w = int(e.event_time // WINDOW * WINDOW)
        if w in emitted:
            dropped += 1
        else:
            counts[w] = counts.get(w, 0) + 1
        max_t = max(max_t, e.event_time)
        watermark = max_t - allowed_lateness
        for start in [s for s in counts if s + WINDOW <= watermark]:
            emitted[start] = counts.pop(start)
    emitted.update(counts)
    truth = truth_per_minute()
    return {"dropped": dropped, "wrong_windows": sum(emitted.get(w, 0) != n for w, n in truth.items())}
""",
             call="[stream_windows(clicks, l) for l in (5, 60, 600)]",
             after="More allowed lateness means fewer dropped clicks but results arrive later (a window closes only after the watermark passes it). Teams pick it from the lateness profile — often the p99 — and send very late events to a side output for correction."),
        dict(title="Sessionize users",
             task="""
A **session** is a run of a user's clicks with no gap longer than 30 minutes (1,800 s). Write `sessions(evs)` that dedupes on `event_id`, orders each user's clicks by `event_time`, and returns a dict:
- `sessions`: total number of sessions,
- `users_with_2plus`: users with more than one session,
- `avg_clicks`: average clicks per session (round to 2),
- `avg_minutes`: average session length (last click − first click) in minutes (round to 2).
""",
             hint="Sort by user and time; a new session starts where the user changes or `event_time.diff() > 1800`. `cumsum()` of that flag numbers the sessions.",
             starter="""
def sessions(evs):
    raise NotImplementedError
""",
             solution="""
def sessions(evs):
    d = evs.drop_duplicates("event_id").sort_values(["user_id", "event_time"])
    new = (d["user_id"] != d["user_id"].shift()) | (d["event_time"].diff() > 1800)
    d = d.assign(session=new.cumsum())
    s = d.groupby("session").agg(user=("user_id", "first"), clicks=("event_id", "size"),
                                 start=("event_time", "min"), end=("event_time", "max"))
    return {"sessions": len(s), "users_with_2plus": int((s.groupby("user").size() > 1).sum()),
            "avg_clicks": round(s["clicks"].mean(), 2), "avg_minutes": round(((s["end"] - s["start"]) / 60).mean(), 2)}
""",
             call="sessions(clicks)"),
        dict(title="Survive a crash: exactly-once counts",
             task="""
The job counts views per page and **checkpoints** every `every` events. It crashes right after processing the event at position `crash_at` (0-based, arrival order, duplicates already removed) and restarts from its last checkpoint.

Write `run_with_crash(evs, every, crash_at, atomic)` returning the final total of the page counts:
- `atomic=True`: the checkpoint saves the **offset and the counts together** (as Flink and Spark do). After the crash, restore both and continue from the checkpoint.
- `atomic=False`: counts are written straight to the sink after every event, but the offset is only saved at checkpoints. After the crash, the sink keeps everything, and the job re-reads from the last saved offset — so some events are counted twice.

Return `[atomic total, non-atomic total, true total]`.
""",
             hint="Work on `evs.drop_duplicates('event_id').sort_values('offset')` as a list. A checkpoint happens after event i when `(i + 1) % every == 0`.",
             starter="""
def run_with_crash(evs, every, crash_at, atomic):
    raise NotImplementedError


def crash_test():
    d = clicks.drop_duplicates("event_id")
    return [run_with_crash(clicks, 100, 1234, True), run_with_crash(clicks, 100, 1234, False), len(d)]
""",
             solution="""
def run_with_crash(evs, every, crash_at, atomic):
    stream = evs.drop_duplicates("event_id").sort_values("offset")["page"].tolist()
    counts, saved_counts, saved_offset = {}, {}, 0
    for i in range(crash_at + 1):
        counts[stream[i]] = counts.get(stream[i], 0) + 1
        if (i + 1) % every == 0:
            saved_counts, saved_offset = dict(counts), i + 1
    if atomic:
        counts = dict(saved_counts)
    for page in stream[saved_offset:]:
        counts[page] = counts.get(page, 0) + 1
    return sum(counts.values())


def crash_test():
    d = clicks.drop_duplicates("event_id")
    return [run_with_crash(clicks, 100, 1234, True), run_with_crash(clicks, 100, 1234, False), len(d)]
""",
             call="crash_test()"),
        dict(title="Top pages in hopping windows",
             task="""
The dashboard shows the **top pages over the last 5 minutes, updated every minute** — a hopping (sliding) window of 300 s that advances by 60 s. Write `top_pages(evs, start, k=3)` returning the `k` most viewed pages (unique clicks, ties by page name) as `[page, views]` pairs for the window `[start, start + 300)` by event time.

The check asks for the windows starting at 600, 1800 and 3000 s.
""",
             starter="""
def top_pages(evs, start, k=3):
    raise NotImplementedError
""",
             solution="""
def top_pages(evs, start, k=3):
    d = evs.drop_duplicates("event_id")
    d = d[(d["event_time"] >= start) & (d["event_time"] < start + 300)]
    c = d["page"].value_counts()
    return sorted(([p, int(n)] for p, n in c.items()), key=lambda x: (-x[1], x[0]))[:k]
""",
             call="[top_pages(clicks, s) for s in (600, 1800, 3000)]"),
        dict(title="The live funnel",
             task="""
Count how many **users** reached each funnel step **in order**, within any session: `home → product → cart → checkout`. A user reaches step n if, after reaching step n−1, they later (by event time) visit the step-n page. Return `{"home": …, "product": …, "cart": …, "checkout": …}` plus `"conversion_pct"`: checkout ÷ home × 100, rounded to 1.
""",
             hint="For each user, walk their deduped clicks in event-time order with a pointer to the next step you're waiting for.",
             starter="""
FUNNEL = ["home", "product", "cart", "checkout"]


def funnel(evs):
    raise NotImplementedError
""",
             solution="""
FUNNEL = ["home", "product", "cart", "checkout"]


def funnel(evs):
    d = evs.drop_duplicates("event_id").sort_values(["user_id", "event_time"])
    reached = {s: 0 for s in FUNNEL}
    for _, pages in d.groupby("user_id")["page"]:
        step = 0
        for p in pages:
            if step < len(FUNNEL) and p == FUNNEL[step]:
                reached[p] += 1
                step += 1
    reached["conversion_pct"] = round(reached["checkout"] / reached["home"] * 100, 1)
    return reached
""",
             call="funnel(clicks)"),
    ],
    extra=[
        ("## See it\n\nThe correct per-minute counts against what a job windowing by arrival time would show.",
         """
try:
    import matplotlib.pyplot as plt
    a, b = per_minute(clicks), by_arrival(clicks)
    ws = sorted(a.keys() | b.keys())
    plt.figure(figsize=(9, 3))
    plt.plot([w / 60 for w in ws], [a.get(w, 0) for w in ws], label="by event time (correct)")
    plt.plot([w / 60 for w in ws], [b.get(w, 0) for w in ws], label="by arrival time", alpha=0.7)
    plt.xlabel("minute after 10:00"); plt.ylabel("clicks"); plt.legend(); plt.tight_layout(); plt.show()
except NotImplementedError:
    print("Finish milestone 2 to see the chart.")
"""),
    ],
    present="""
Write a **one-page design** for the live dashboard:

1. **Pipeline:** app → Kafka (partitioned by `user_id`) → stream processor → metrics store → dashboard.
2. **Time:** why event time, your chosen allowed lateness (justify it with your lateness profile and the watermark trade-off table), and what happens to later events.
3. **Correctness:** dedupe by `event_id`, atomic checkpoints, and your crash-test numbers.
4. **Metrics:** windows, sessions, top pages and the funnel, with their definitions.
""",
    resume=[
        "Built streaming clickstream metrics (per-minute counts, sessions, top pages, funnel) using event-time windows and watermarks; profiled lateness (p95 N s) and chose allowed lateness from the latency/completeness trade-off.",
        "Proved exactly-once results across a crash with atomic offset+state checkpoints (N vs N double-counted with a non-atomic sink).",
        "Deduplicated N retried events by event id and sessionized N users with a 30-minute inactivity gap.",
    ],
    interview=[
        "Event time vs processing time: which do you window on, and why?",
        "What is a watermark? How do you choose the allowed lateness?",
        "What happens to an event that arrives after its window has closed? What are your options?",
        "How do Flink or Spark achieve exactly-once? What has to be true of the sink?",
        "At-least-once delivery produced duplicates. Where in the pipeline do you dedupe, and how long do you remember ids?",
        "Tumbling vs hopping vs session windows — give a use case for each.",
        "Your per-minute counts jump when a mobile release ships. How do you investigate?",
        "How would you partition the Kafka topic for this job, and why?",
    ],
    extensions=[
        "Run it for real: a Python click generator → Kafka → **Spark Structured Streaming** with `withWatermark` and `window`, writing to a console or Delta sink.",
        "Kill the Spark job mid-stream and restart it from its checkpoint folder; compare totals with a batch recount.",
        "Send late events to a side output and run a nightly batch that corrects past windows.",
        "Add a live chart with Streamlit reading from the metrics table.",
        "Bound the dedupe state with a TTL and measure how many duplicates slip through for different TTLs.",
    ],
)
