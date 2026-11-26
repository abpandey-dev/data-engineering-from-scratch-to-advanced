import numpy as np
import pandas as pd

CITIES = ["Pune", "Delhi", "Mumbai", "Bengaluru", "Chennai", "Hyderabad", "Kolkata", "Jaipur"]
SEGMENTS = ["consumer", "smb", "enterprise"]
CATEGORIES = ["electronics", "home", "fashion", "books", "sports"]


def make_data(rng):
    products = pd.DataFrame({
        "product_id": [f"P{i:03d}" for i in range(1, 31)],
        "category": [CATEGORIES[i % 5] for i in range(30)],
        "list_price": np.round(rng.uniform(5, 400, 30), 2),
    })
    n = 400
    day1 = pd.DataFrame({
        "customer_id": [f"C{i:04d}" for i in range(1, n + 1)],
        "city": rng.choice(CITIES, n),
        "segment": rng.choice(SEGMENTS, n, p=[0.7, 0.22, 0.08]),
    })
    day2 = day1.copy()
    moved = rng.choice(n, 40, replace=False)
    day2.loc[moved, "city"] = [CITIES[(CITIES.index(c) + 1 + k % 3) % 8] for k, c in enumerate(day2.loc[moved, "city"])]
    upgraded = rng.choice(n, 15, replace=False)
    day2.loc[upgraded, "segment"] = ["enterprise" if s != "enterprise" else "smb" for s in day2.loc[upgraded, "segment"]]
    new = pd.DataFrame({"customer_id": [f"C{i:04d}" for i in range(n + 1, n + 21)],
                        "city": rng.choice(CITIES, 20), "segment": rng.choice(SEGMENTS, 20)})
    day2 = pd.concat([day2, new], ignore_index=True)

    m = 6000
    dates = pd.to_datetime("2026-01-01") + pd.to_timedelta(rng.integers(0, 181, m), unit="D")
    dates = np.sort(dates.values)
    late = dates >= np.datetime64("2026-04-01")
    cust = np.where(late & (rng.random(m) < 0.06), rng.choice(new["customer_id"], m), rng.choice(day1["customer_id"], m))
    prod = rng.choice(products["product_id"], m)
    price = products.set_index("product_id").loc[prod, "list_price"].values * rng.choice([1.0, 0.9, 0.8], m, p=[0.7, 0.2, 0.1])
    orders = pd.DataFrame({
        "order_id": [f"O{i:05d}" for i in range(1, m + 1)],
        "order_date": pd.to_datetime(dates).strftime("%Y-%m-%d"),
        "customer_id": cust,
        "product_id": prod,
        "qty": rng.integers(1, 6, m),
        "unit_price": np.round(price, 2),
        "status": rng.choice(["completed", "cancelled", "returned"], m, p=[0.86, 0.09, 0.05]),
    })
    orders["ingested_at"] = (pd.to_datetime(orders["order_date"]) + pd.Timedelta(hours=2)).dt.strftime("%Y-%m-%d %H:%M:%S")
    orders.loc[rng.choice(m, 40, replace=False), "customer_id"] = None
    orders.loc[rng.choice(m, 25, replace=False), "qty"] = -1
    orders.loc[rng.choice(m, 30, replace=False), "unit_price"] = np.nan
    dup = orders.loc[rng.choice(m, 150, replace=False)].copy()
    dup["ingested_at"] = (pd.to_datetime(dup["ingested_at"]) + pd.Timedelta(hours=20)).dt.strftime("%Y-%m-%d %H:%M:%S")
    dup.loc[dup.index[:60], "status"] = "returned"
    orders = pd.concat([orders, dup]).sample(frac=1, random_state=7).reset_index(drop=True)
    return {"wh_orders_raw.csv": orders, "wh_products.csv": products,
            "wh_customers_2026-01-01.csv": day1, "wh_customers_2026-04-01.csv": day2}


PROJECT = dict(
    slug="batch-warehouse",
    title="Batch Warehouse: From Messy Exports to a Star Schema",
    role="Data Engineer / Analytics Engineer",
    level="Intermediate",
    hours="8–10",
    prereq="SQL Foundations, Advanced SQL, Data Modelling, Pipeline Patterns, Data Quality, Warehouses & dbt",
    summary="Turn messy order exports into a tested star schema: profile, dedupe and quarantine bad rows, build a date dimension and an SCD type 2 customer dimension, join a fact table point-in-time in SQL, write data tests, make loads idempotent and publish a KPI mart.",
    skills=["data profiling", "deduplication", "quarantine", "star schema", "SCD type 2", "SQL joins", "data tests", "idempotent loads", "SQLite"],
    brief="""
**The situation.** An online shop exports its orders every night as a CSV. Analysts have been building reports straight from these files, and the numbers never agree: some orders appear twice, some have no customer, a few have negative quantities, and when a customer moves city, last year's sales suddenly "move" with them.

You are the new data engineer. Build a small **warehouse** the analysts can trust: clean the raw data, model it as a **star schema** (a fact table of sales, surrounded by dimensions), keep customer **history** correctly, prove it with **data tests**, and make the nightly load safe to re-run.

Everything runs in pandas and SQLite, so it opens in Colab. The same design moves straight to dbt on Snowflake, BigQuery or Postgres.
""",
    deliverable="a cleaning step with a quarantine table, `dim_date`, an SCD type 2 `dim_customer`, a `fact_sales` table in SQLite joined point-in-time, a data-test report, an idempotent monthly load and a revenue-by-segment KPI mart.",
    data_notes="""
**wh_orders_raw.csv** — about 6,150 rows: `order_id, order_date, customer_id, product_id, qty, unit_price, status, ingested_at`. The source re-sends some orders later with a new `ingested_at` (and sometimes a new status) — the **latest** version is the truth. Some rows are broken.

**wh_products.csv** — 30 products: `product_id, category, list_price`.

**wh_customers_2026-01-01.csv** and **wh_customers_2026-04-01.csv** — two full snapshots of the customer table (`customer_id, city, segment`). Between them, some customers moved or changed segment, and 20 new customers signed up.
""",
    setup="""
import sqlite3
raw = load("wh_orders_raw.csv")
products = load("wh_products.csv")
snap1 = load("wh_customers_2026-01-01.csv")
snap2 = load("wh_customers_2026-04-01.csv")
OPEN_END = "9999-12-31"
conn = sqlite3.connect(":memory:")


# Helpers used by later milestones (they call your functions when run).
def good_orders():
    return clean(raw)[0]


def customers():
    return scd2(snap1, snap2, "2026-04-01")


def clean_summary():
    good, quarantine = clean(raw)
    return [len(good), len(quarantine), round(good["revenue"].sum(), 2), quarantine["reason"].value_counts().to_dict()]


def scd2_summary():
    dim = customers()
    return [len(dim), int(dim["is_current"].sum()), int((dim.groupby("customer_id").size() > 1).sum()), dim.iloc[0].tolist()]


def fact_summary():
    fact = build_fact()
    return [len(fact), int(fact["customer_sk"].isna().sum()), round(fact["revenue"].sum(), 2)]
""",
    milestones=[
        dict(title="Profile the raw data",
             task="""
Never load data you haven't looked at. Write `profile(df)` returning a dict with:
- `rows`: number of rows,
- `duplicate_order_ids`: how many rows are *extra* copies of an `order_id` (rows minus distinct ids),
- `null_customer`: rows with no `customer_id`,
- `bad_qty`: rows with `qty <= 0`,
- `null_price`: rows with no `unit_price`.
""",
             starter="""
def profile(df):
    raise NotImplementedError
""",
             solution="""
def profile(df):
    return {"rows": len(df),
            "duplicate_order_ids": len(df) - df["order_id"].nunique(),
            "null_customer": int(df["customer_id"].isna().sum()),
            "bad_qty": int((df["qty"] <= 0).sum()),
            "null_price": int(df["unit_price"].isna().sum())}
""",
             call="profile(raw)"),
        dict(title="Clean, dedupe and quarantine",
             task="""
Write `clean(df)` returning `(good, quarantine)`:
1. Keep only the **latest** version of each `order_id` (highest `ingested_at`).
2. Rows with no `customer_id` or `qty <= 0` go to `quarantine` (with a `reason` column: `"no customer"` or `"bad qty"`, checking customer first). Never silently drop data — someone will ask where it went.
3. In `good`, fill a missing `unit_price` with the product's `list_price`, and add `revenue = qty × unit_price` for `completed` orders, else 0.

Both frames should be sorted by `order_id` with a fresh index. The check compares row counts and total revenue.
""",
             hint="`sort_values('ingested_at').drop_duplicates('order_id', keep='last')`; use `map` with `products.set_index('product_id')['list_price']` to fill prices.",
             starter="""
def clean(df):
    raise NotImplementedError
""",
             solution="""
def clean(df):
    latest = df.sort_values("ingested_at").drop_duplicates("order_id", keep="last")
    reason = np.where(latest["customer_id"].isna(), "no customer", np.where(latest["qty"] <= 0, "bad qty", ""))
    quarantine = latest[reason != ""].assign(reason=reason[reason != ""])
    good = latest[reason == ""].copy()
    good["unit_price"] = good["unit_price"].fillna(good["product_id"].map(products.set_index("product_id")["list_price"]))
    good["revenue"] = np.where(good["status"] == "completed", good["qty"] * good["unit_price"], 0.0)
    tidy = lambda d: d.sort_values("order_id").reset_index(drop=True)
    return tidy(good), tidy(quarantine)
""",
             call="clean_summary()"),
        dict(title="Build the date dimension",
             task="""
Every warehouse has a `dim_date`: one row per calendar day, so reports can group by month, quarter or weekday without date maths in every query.

Write `dim_date(start, end)` returning a DataFrame with columns `date_key` (int like `20260131`), `date` (`"2026-01-31"`), `month` (`"2026-01"`), `quarter` (`"2026-Q1"`), `weekday` (`"Saturday"`) and `is_weekend` (bool), for every day from `start` to `end` inclusive.
""",
             starter="""
def dim_date(start, end):
    raise NotImplementedError
""",
             solution="""
def dim_date(start, end):
    d = pd.date_range(start, end, freq="D")
    return pd.DataFrame({"date_key": d.strftime("%Y%m%d").astype(int), "date": d.strftime("%Y-%m-%d"),
                         "month": d.strftime("%Y-%m"), "quarter": d.year.astype(str) + "-Q" + d.quarter.astype(str),
                         "weekday": d.day_name(), "is_weekend": d.dayofweek >= 5})
""",
             call="[len(dim_date('2026-01-01', '2026-06-30')), int(dim_date('2026-01-01', '2026-06-30')['is_weekend'].sum()), dim_date('2026-01-01', '2026-06-30').iloc[89].tolist()]"),
        dict(title="Keep customer history: SCD type 2",
             task="""
When a customer moves from Pune to Delhi, their **old** orders should still count for Pune. A **slowly changing dimension type 2** keeps every version of a customer with the dates it was true.

Write `scd2(old, new, change_date, start="2026-01-01")` returning `dim_customer` with columns `customer_sk` (1, 2, 3… in the final row order), `customer_id, city, segment, valid_from, valid_to, is_current`:
- every customer in `old` gets a version valid from `start`;
- if their `city` or `segment` differs in `new`, close that version (`valid_to = change_date`, `is_current = False`) and add a new current version from `change_date`;
- customers only in `new` get one version from `change_date`;
- open versions have `valid_to = OPEN_END`.

Sort by `customer_id`, then `valid_from`, before numbering.
""",
             hint="Merge old and new on `customer_id`; a row changed if either attribute differs. Build the closed, kept and new versions as three frames and concatenate.",
             starter="""
def scd2(old, new, change_date, start="2026-01-01"):
    raise NotImplementedError
""",
             solution="""
def scd2(old, new, change_date, start="2026-01-01"):
    m = old.merge(new, on="customer_id", how="left", suffixes=("", "_new"))
    changed = (m["city"] != m["city_new"]) | (m["segment"] != m["segment_new"])
    first = m[["customer_id", "city", "segment"]].assign(valid_from=start, valid_to=np.where(changed, change_date, OPEN_END), is_current=~changed)
    second = m.loc[changed, ["customer_id", "city_new", "segment_new"]].set_axis(["customer_id", "city", "segment"], axis=1)
    arrivals = new[~new["customer_id"].isin(old["customer_id"])]
    later = pd.concat([second, arrivals]).assign(valid_from=change_date, valid_to=OPEN_END, is_current=True)
    dim = pd.concat([first, later]).sort_values(["customer_id", "valid_from"]).reset_index(drop=True)
    dim.insert(0, "customer_sk", range(1, len(dim) + 1))
    return dim
""",
             call="scd2_summary()"),
        dict(title="Join the fact table point-in-time, in SQL",
             task="""
Load your clean orders (`good_orders()`), customer dimension (`customers()`) and `products` into SQLite (`conn`) as tables `stg_orders`, `dim_customer` and `dim_product`, then write `build_fact()` that runs **one SQL query** creating `fact_sales` and returns it as a DataFrame.

Each order must get the `customer_sk` of the version that was valid **on the order date** (`valid_from <= order_date < valid_to`). Columns: `order_id, date_key` (int YYYYMMDD), `customer_sk, product_id, qty, revenue, status`, ordered by `order_id`.

The check reports the row count, how many orders found no customer version (should be 0), and revenue.
""",
             hint="`CAST(REPLACE(o.order_date, '-', '') AS INTEGER)` makes the date key. Use a LEFT JOIN so missing matches show up as NULL instead of disappearing.",
             starter="""
def build_fact():
    raise NotImplementedError
""",
             solution="""
def build_fact():
    good_orders().to_sql("stg_orders", conn, if_exists="replace", index=False)
    customers().to_sql("dim_customer", conn, if_exists="replace", index=False)
    products.to_sql("dim_product", conn, if_exists="replace", index=False)
    conn.execute("DROP TABLE IF EXISTS fact_sales")
    conn.execute('''
        CREATE TABLE fact_sales AS
        SELECT o.order_id, CAST(REPLACE(o.order_date, '-', '') AS INTEGER) AS date_key,
               c.customer_sk, o.product_id, o.qty, o.revenue, o.status
        FROM stg_orders o
        LEFT JOIN dim_customer c
          ON c.customer_id = o.customer_id AND c.valid_from <= o.order_date AND o.order_date < c.valid_to
        ORDER BY o.order_id''')
    return pd.read_sql("SELECT * FROM fact_sales", conn)
""",
             call="fact_summary()"),
        dict(title="Write data tests",
             task="""
Tests are how a warehouse earns trust (dbt calls them `unique`, `not_null`, `relationships`). Write `run_tests()` that queries SQLite and returns a dict of test name → `True` (pass) or `False`:
- `fact_order_id_unique`: no `order_id` appears twice in `fact_sales`;
- `fact_customer_not_null`: no NULL `customer_sk`;
- `fact_product_exists`: every `product_id` exists in `dim_product`;
- `one_current_version`: every customer has exactly one `is_current` row in `dim_customer`;
- `revenue_reconciles`: `SUM(revenue)` in `fact_sales` equals the one in `stg_orders` (to the cent).
""",
             starter="""
def run_tests():
    raise NotImplementedError
""",
             solution="""
def run_tests():
    one = lambda sql: conn.execute(sql).fetchone()[0]
    return {
        "fact_order_id_unique": one("SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM fact_sales") == 0,
        "fact_customer_not_null": one("SELECT COUNT(*) FROM fact_sales WHERE customer_sk IS NULL") == 0,
        "fact_product_exists": one("SELECT COUNT(*) FROM fact_sales f LEFT JOIN dim_product p USING (product_id) WHERE p.product_id IS NULL") == 0,
        "one_current_version": one("SELECT COUNT(*) FROM (SELECT customer_id FROM dim_customer GROUP BY customer_id HAVING SUM(is_current) != 1)") == 0,
        "revenue_reconciles": one("SELECT ROUND((SELECT SUM(revenue) FROM fact_sales) - (SELECT SUM(revenue) FROM stg_orders), 2)") == 0,
    }
""",
             call="run_tests()",
             after="All five should pass. Try breaking one on purpose — insert a duplicate row into `fact_sales` — and watch the test catch it. That's the habit."),
        dict(title="Make the load safe to re-run",
             task="""
Nightly jobs fail and get re-run. A load that simply appends would double the data. Write `load_month(month)` (e.g. `"2026-03"`) that rebuilds just that month's slice of a `sales_by_day` table **idempotently**: delete the month's rows, then insert one row per `date_key` with `orders` (count) and `revenue` (sum, rounded to 2) from `fact_sales`, inside one transaction. Return the number of rows in `sales_by_day` afterwards.

The check creates the table, loads March, loads March **again**, then loads April.
""",
             hint="`with conn:` wraps statements in a transaction. Month bounds as date keys: `202603 * 100` to `202603 * 100 + 99`.",
             starter="""
def load_month(month):
    raise NotImplementedError


def three_loads():
    conn.execute("DROP TABLE IF EXISTS sales_by_day")
    conn.execute("CREATE TABLE sales_by_day (date_key INTEGER PRIMARY KEY, orders INTEGER, revenue REAL)")
    return [load_month("2026-03"), load_month("2026-03"), load_month("2026-04")]
""",
             solution="""
def load_month(month):
    lo = int(month.replace("-", "")) * 100
    with conn:
        conn.execute("DELETE FROM sales_by_day WHERE date_key BETWEEN ? AND ?", (lo, lo + 99))
        conn.execute('''INSERT INTO sales_by_day
                        SELECT date_key, COUNT(*), ROUND(SUM(revenue), 2) FROM fact_sales
                        WHERE date_key BETWEEN ? AND ? GROUP BY date_key''', (lo, lo + 99))
    return conn.execute("SELECT COUNT(*) FROM sales_by_day").fetchone()[0]


def three_loads():
    conn.execute("DROP TABLE IF EXISTS sales_by_day")
    conn.execute("CREATE TABLE sales_by_day (date_key INTEGER PRIMARY KEY, orders INTEGER, revenue REAL)")
    return [load_month("2026-03"), load_month("2026-03"), load_month("2026-04")]
""",
             call="three_loads()"),
        dict(title="Publish the KPI mart",
             task="""
Analysts want **completed revenue by month and customer segment** — using the segment the customer had *when they ordered*. Write `segment_mart()` returning a DataFrame from one SQL query with columns `month` (`"2026-01"`), `segment`, `orders` (completed orders) and `revenue` (rounded to 2), sorted by month then segment.
""",
             hint="Join `fact_sales` to `dim_customer` on `customer_sk` — the surrogate key already points at the right version.",
             starter="""
def segment_mart():
    raise NotImplementedError
""",
             solution="""
def segment_mart():
    return pd.read_sql('''
        SELECT substr(CAST(f.date_key AS TEXT), 1, 4) || '-' || substr(CAST(f.date_key AS TEXT), 5, 2) AS month,
               c.segment, COUNT(*) AS orders, ROUND(SUM(f.revenue), 2) AS revenue
        FROM fact_sales f JOIN dim_customer c USING (customer_sk)
        WHERE f.status = 'completed'
        GROUP BY month, c.segment ORDER BY month, c.segment''', conn)
""",
             call="segment_mart()"),
    ],
    extra=[
        ("## See it\n\nRevenue by segment per month, from your mart.",
         """
try:
    import matplotlib.pyplot as plt
    segment_mart().pivot(index="month", columns="segment", values="revenue").plot(kind="bar", stacked=True, figsize=(8, 3.5))
    plt.title("Completed revenue by segment"); plt.ylabel("revenue"); plt.tight_layout(); plt.show()
except NotImplementedError:
    print("Finish milestone 8 to see the chart.")
"""),
    ],
    present="""
Write a one-page **README** for the warehouse:

1. **Problem:** what was wrong with the raw exports (use your profile numbers).
2. **Model:** a diagram of `fact_sales` with `dim_customer`, `dim_product` and `dim_date`, and the grain (one row per order).
3. **Decisions:** why latest-wins dedupe, why quarantine instead of drop, why SCD type 2 for customers but not products.
4. **Proof:** the data-test results and the rerun check.
5. **Next:** how you'd run it nightly (Airflow) and move it to dbt.
""",
    resume=[
        "Built a star-schema warehouse (fact + 3 dimensions, SCD type 2 customers) from raw order exports, deduplicating N re-sent orders and quarantining N bad rows instead of dropping them.",
        "Wrote point-in-time SQL joins so historical revenue stays with the customer's segment and city at order time; added 5 automated data tests (uniqueness, not-null, referential integrity, reconciliation).",
        "Made daily loads idempotent (delete-insert by partition in a transaction), so failed runs can be safely retried.",
    ],
    interview=[
        "What is the grain of your fact table, and why does it matter?",
        "Explain SCD type 1 vs type 2. When would you use each?",
        "A late-arriving order shows up for a customer who changed segment last month. Which version does it join to, and why?",
        "Why do you quarantine bad rows rather than drop them?",
        "How do you make a batch load idempotent? What goes wrong with plain appends?",
        "Your revenue test fails by ₹12.40 after a deploy. How do you investigate?",
        "Surrogate keys vs natural keys: why does the fact table use `customer_sk`?",
        "How would this look in dbt? Which parts become models, tests, snapshots and seeds?",
    ],
    extensions=[
        "Rebuild it in **dbt** with DuckDB: staging models, a `snapshot` for customers, `unique`/`not_null`/`relationships` tests, and docs.",
        "Schedule it with **Airflow**: one task per layer, a daily partition, retries, and a backfill for January–June.",
        "Write the clean data as partitioned **Parquet** (`order_date=YYYY-MM-DD/`) and query it with DuckDB.",
        "Add a `dim_product` SCD type 2 for price changes and compare revenue at list price vs actual price.",
        "Use a public dataset (e.g. NYC taxi trips or an open retail dataset) and the same design end to end.",
    ],
)
