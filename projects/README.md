# Guided Projects

Six guided, end-to-end data engineering projects, each modelled on a real platform task. They run in plain Python, pandas and SQLite, so they open in Colab with nothing to install. Every project has a business brief, realistic data, 6–8 milestones whose answers are **checked automatically**, hints, a hidden reference solution, how to present it, resume bullets and the interview questions you'll be asked about it.

**Web page:** https://abpandey-dev.github.io/data-engineering-from-scratch-to-advanced/projects/

| # | Project | Role | Level | Hours | Skills | Open |
|---|---|---|---|---|---|---|
| 1 | [Batch Warehouse: From Messy Exports to a Star Schema](01_batch-warehouse.ipynb) | Data Engineer / Analytics Engineer | Intermediate | 8–10 | data profiling, deduplication, quarantine, star schema, SCD type 2 | [Colab](https://colab.research.google.com/github/abpandey-dev/data-engineering-from-scratch-to-advanced/blob/main/projects/01_batch-warehouse.ipynb) |
| 2 | [Change Data Capture Into a Lakehouse Table](02_cdc-to-lake.ipynb) | Data Engineer / Platform Engineer | Advanced | 8–10 | CDC, Debezium-style events, log sequence numbers, upserts and deletes, reconciliation | [Colab](https://colab.research.google.com/github/abpandey-dev/data-engineering-from-scratch-to-advanced/blob/main/projects/02_cdc-to-lake.ipynb) |
| 3 | [Real-Time Clickstream Metrics That Stay Correct](03_streaming-metrics.ipynb) | Data Engineer (Streaming) | Advanced | 8–10 | event time vs processing time, tumbling and hopping windows, watermarks, late data, sessionization | [Colab](https://colab.research.google.com/github/abpandey-dev/data-engineering-from-scratch-to-advanced/blob/main/projects/03_streaming-metrics.ipynb) |
| 4 | [Build a Mini Airflow: DAGs, Retries, Backfills and SLAs](04_pipeline-orchestrator.ipynb) | Data Engineer / Platform Engineer | Intermediate | 6–8 | DAGs, topological sort, critical path, worker slots, retries | [Colab](https://colab.research.google.com/github/abpandey-dev/data-engineering-from-scratch-to-advanced/blob/main/projects/04_pipeline-orchestrator.ipynb) |
| 5 | [Data Observability: Catch Bad Data Before the Business Does](05_data-observability.ipynb) | Data Engineer / Data Reliability Engineer | Intermediate | 6–8 | freshness SLAs, volume anomaly detection, seasonality, null-rate monitors, schema drift | [Colab](https://colab.research.google.com/github/abpandey-dev/data-engineering-from-scratch-to-advanced/blob/main/projects/05_data-observability.ipynb) |
| 6 | [RAG Ingestion: Keep an AI Assistant's Knowledge Fresh](06_rag-ingestion.ipynb) | Data Engineer for AI / ML Platform Engineer | Advanced | 8–10 | text cleaning, PII redaction, chunking, content hashing, incremental embedding | [Colab](https://colab.research.google.com/github/abpandey-dev/data-engineering-from-scratch-to-advanced/blob/main/projects/06_rag-ingestion.ipynb) |

## How to do a project

1. Open it in Colab (nothing to install) or run it locally with Jupyter.
2. Run the first cell, read the brief, then work milestone by milestone. Each ✅ check tells you when you're right.
3. Write the short report at the end in your own words, and publish the notebook on your GitHub.

Suggested order: do each project after the course topics it lists under **Do it after**, in the order given. Each one ends with how to rebuild it on real tools (Airflow, dbt, Kafka, Spark, Iceberg) once the logic is clear.

## Rebuild

```bash
python3 projects/build_projects.py verify
```

The data is synthetic but realistic, generated with fixed seeds and saved in [data/](data/), so every learner gets the same numbers.
