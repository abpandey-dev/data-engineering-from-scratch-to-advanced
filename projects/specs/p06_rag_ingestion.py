import numpy as np
import pandas as pd

AREAS = ["billing", "password", "shipping", "invoice", "warranty", "delivery", "account", "coupon", "subscription", "refund"]
ASPECTS = ["policy", "limits", "errors", "setup"]
SENTENCES = [
    "This article explains how {area} {aspect} works for every customer.",
    "Most questions about {area} can be solved in a few minutes from your account page.",
    "If something looks wrong, check the {aspect} section before you contact us.",
    "Our team reviews {area} {aspect} changes every month and updates this page.",
    "Business customers may see different {aspect} depending on their plan.",
    "You can find your {area} history under Settings, then Activity.",
    "We send an email whenever your {area} details change.",
    "Please keep your order number ready when you ask about {area}.",
    "Some {aspect} apply only to purchases made in India.",
    "The mobile app and the website follow the same {area} rules.",
]


def _para(rng, area, aspect, extra=""):
    picks = rng.choice(len(SENTENCES), int(rng.integers(3, 5)), replace=False)
    text = " ".join(SENTENCES[i].format(area=area, aspect=aspect) for i in picks)
    return text + (" " + extra if extra else "")


def _doc(rng, i, area, aspect):
    paras = [_para(rng, area, aspect) for _ in range(int(rng.integers(4, 8)))]
    if i % 5 == 0:
        paras[0] = "<p><b>Important:</b> " + paras[0] + "</p>"
    if i % 4 == 0:
        paras.append(f"Questions? Write to support.{area}@example.com or call +91 98{i:03d}{i * 7 % 1000:03d}12.")
    paras.append("© 2026 Example Ltd. All rights reserved.")
    return "\n\n".join(paras)


def make_data(rng):
    v1 = []
    for i, (area, aspect) in enumerate((a, b) for a in AREAS for b in ASPECTS):
        v1.append((f"D{i:03d}", f"{area.title()} {aspect}", "2026-11-01", _doc(rng, i, area, aspect)))
    v1 = pd.DataFrame(v1, columns=["doc_id", "title", "updated_at", "text"])
    v2 = v1.copy()
    edited = [3, 7, 12, 18, 22, 27, 31, 36]
    for k, i in enumerate(edited):
        paras = v2.at[i, "text"].split("\n\n")
        area, aspect = v2.at[i, "title"].lower().split()
        paras[1] = _para(rng, area, aspect, f"From December the {area} {aspect} rule uses code Z{k + 1}{area[:3]}.")
        v2.at[i, "text"] = "\n\n".join(paras)
        v2.at[i, "updated_at"] = "2026-11-20"
    v2 = v2.drop(index=[5, 14, 25, 33])
    new = []
    for j, (area, aspect) in enumerate([("loyalty", "policy"), ("loyalty", "limits"), ("giftcard", "setup"), ("giftcard", "errors")]):
        new.append((f"D{40 + j:03d}", f"{area.title()} {aspect}", "2026-11-20", _doc(rng, 40 + j, area, aspect)))
    v2 = pd.concat([v2, pd.DataFrame(new, columns=v1.columns)], ignore_index=True)
    qa = []
    for i in [0, 9, 17, 21, 30, 38, 2, 11, 26, 35]:
        area, aspect = v1.at[i, "title"].lower().split()
        qa.append((f"How does {area} {aspect} work?", v1.at[i, "doc_id"], f"{area} {aspect}"))
    for k, i in enumerate(edited[:6]):
        area, aspect = v1.at[i, "title"].lower().split()
        qa.append((f"Which code does the {area} {aspect} rule use from December?", v1.at[i, "doc_id"], f"Z{k + 1}{area[:3]}"))
    for j, (area, aspect) in enumerate([("loyalty", "policy"), ("loyalty", "limits"), ("giftcard", "setup"), ("giftcard", "errors")]):
        qa.append((f"Tell me about {area} {aspect}", f"D{40 + j:03d}", f"{area} {aspect}"))
    return {"kb_docs_v1.csv": v1, "kb_docs_v2.csv": v2, "kb_questions.csv": pd.DataFrame(qa, columns=["question", "doc_id", "answer"])}


PROJECT = dict(
    slug="rag-ingestion",
    title="RAG Ingestion: Keep an AI Assistant's Knowledge Fresh",
    role="Data Engineer for AI / ML Platform Engineer",
    level="Advanced",
    hours="8–10",
    prereq="Python for Pipelines, Pipeline Patterns, Data Quality & Observability, Data Engineering for AI",
    summary="Build the data pipeline behind a RAG assistant: clean and redact documents, chunk them by structure, plan incremental re-embedding with content hashes, keep the vector index in sync with edits and deletes, measure retrieval recall for a fresh vs stale index, and estimate embedding cost.",
    skills=["text cleaning", "PII redaction", "chunking", "content hashing", "incremental embedding", "vector index upserts and deletes", "recall@k", "cost estimation"],
    brief="""
**The situation.** The support team's AI assistant answers customers from the help centre. Last week it confidently quoted a policy that was **changed** two weeks ago, and it cited an article that had been **deleted**. The model is fine — the **data pipeline** feeding it is not: it embedded the help centre once and never updated it.

You'll build a proper ingestion pipeline: clean and redact the articles, split them into chunks, embed only what **changed** (embeddings cost money and time), apply edits and deletes to the index, and prove with an evaluation that a fresh index answers questions a stale one can't.

The embedding model here is a small deterministic stand-in (a hashed bag of words), so everything runs offline and for free. In production you'd call a real embedding model; the pipeline logic is identical.
""",
    deliverable="a clean-and-redact step, structure-aware chunking, an incremental re-embedding plan from content hashes, an index kept in sync (with an audit for orphans), recall@3 for fresh vs stale indexes, and a daily cost estimate for full vs incremental runs.",
    data_notes="""
**kb_docs_v1.csv** — the help centre on 1 November: `doc_id, title, updated_at, text`. Paragraphs are separated by blank lines; some contain HTML, support emails and phone numbers, and every article ends with a copyright footer.

**kb_docs_v2.csv** — the help centre on 20 November: some articles edited, 4 deleted, 4 new.

**kb_questions.csv** — 20 customer questions with the `doc_id` that answers each and the `answer` text that the retrieved chunk must contain, for evaluation.
""",
    setup="""
import hashlib, re, zlib
v1 = load("kb_docs_v1.csv")
v2 = load("kb_docs_v2.csv")
questions = load("kb_questions.csv")
DIM = 256


def embed(text):
    \"\"\"A stand-in embedding model: hashed bag of words, L2-normalised. Same text → same vector.\"\"\"
    v = np.zeros(DIM)
    for w in re.findall(r"[a-z0-9_]+", text.lower()):
        v[zlib.crc32(w.encode()) % DIM] += 1
    n = np.linalg.norm(v)
    return v / n if n else v


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def all_chunks(docs):
    \"\"\"{chunk_id: text} for every document, using your clean_text and chunk_doc.\"\"\"
    out = {}
    for d in docs.itertuples():
        for i, c in enumerate(chunk_doc(clean_text(d.text)[0])):
            out[f"{d.doc_id}#{i}"] = c
    return out
""",
    milestones=[
        dict(title="Clean and redact",
             task="""
Write `clean_text(text)` returning `(clean, redactions)`:
1. remove HTML tags (`<...>`),
2. drop any paragraph (split on blank lines) that starts with `©` — boilerplate pollutes every chunk,
3. replace email addresses with `[EMAIL]` and phone numbers like `+91 98003000012` (a `+`, digits, a space, 10–12 digits) with `[PHONE]` — never send personal data to an embedding API,
4. collapse runs of spaces inside each paragraph and keep paragraphs joined by a blank line.

`redactions` is the number of emails plus phones replaced. The check totals over all v1 documents.
""",
             hint="`re.sub(r'<[^>]+>', '', text)`; emails: `r'[\\w.+-]+@[\\w-]+\\.[\\w.]+'`; phones: `r'\\+\\d{1,3} \\d{10,12}'`. `re.subn` returns the count too.",
             starter="""
def clean_text(text):
    raise NotImplementedError


def clean_report():
    results = [clean_text(t) for t in v1["text"]]
    return [sum(r[1] for r in results), sum("©" in r[0] or "<" in r[0] for r in results), results[0][0][:80]]
""",
             solution="""
def clean_text(text):
    text = re.sub(r"<[^>]+>", "", text)
    text, emails = re.subn(r"[\\w.+-]+@[\\w-]+\\.[\\w.]+", "[EMAIL]", text)
    text, phones = re.subn(r"\\+\\d{1,3} \\d{10,12}", "[PHONE]", text)
    paras = [" ".join(p.split()) for p in text.split("\\n\\n")]
    return "\\n\\n".join(p for p in paras if p and not p.startswith("©")), emails + phones


def clean_report():
    results = [clean_text(t) for t in v1["text"]]
    return [sum(r[1] for r in results), sum("©" in r[0] or "<" in r[0] for r in results), results[0][0][:80]]
""",
             call="clean_report()"),
        dict(title="Chunk by structure",
             task="""
Write `chunk_doc(text, max_words=80)`: make **each paragraph its own chunk**; a paragraph longer than `max_words` is cut into consecutive pieces of at most `max_words` words. Paragraph chunks stay about one thing, and — as you'll see — a chunk's boundaries depend only on its own paragraph, so an edit elsewhere doesn't change it.

The check reports the total chunks for v1 (via `all_chunks(v1)`), the average words per chunk and the largest chunk.
""",
             starter="""
def chunk_doc(text, max_words=80):
    raise NotImplementedError
""",
             solution="""
def chunk_doc(text, max_words=80):
    chunks = []
    for p in text.split("\\n\\n"):
        words = p.split()
        chunks += [" ".join(words[i:i + max_words]) for i in range(0, len(words), max_words)]
    return chunks
""",
             call="[len(all_chunks(v1)), round(np.mean([len(c.split()) for c in all_chunks(v1).values()]), 1), max(len(c.split()) for c in all_chunks(v1).values())]"),
        dict(title="Plan an incremental update",
             task="""
Re-embedding the whole help centre every day is slow and expensive. Write `plan_update(old, new)` comparing two `{chunk_id: text}` maps by **content hash** (`sha`):
- `embed`: chunk ids that are new or whose hash changed,
- `delete`: chunk ids that no longer exist,
- `keep`: chunk ids with the same hash.

Return a dict of the three **sorted** lists. The check reports their sizes for v1 → v2.
""",
             starter="""
def plan_update(old, new):
    raise NotImplementedError
""",
             solution="""
def plan_update(old, new):
    oh = {k: sha(v) for k, v in old.items()}
    nh = {k: sha(v) for k, v in new.items()}
    return {"embed": sorted(k for k in nh if oh.get(k) != nh[k]),
            "delete": sorted(k for k in oh if k not in nh),
            "keep": sorted(k for k in nh if oh.get(k) == nh[k])}
""",
             call="{k: len(v) for k, v in plan_update(all_chunks(v1), all_chunks(v2)).items()}"),
        dict(title="Why chunking strategy changes the bill",
             task="""
Many pipelines chunk by a fixed word window instead. Write `window_chunks(docs, size=80)` returning `{chunk_id: text}` where each cleaned document's words are cut into consecutive windows of `size` words (ids `doc_id#0`, `doc_id#1`, …).

The check compares how many chunks must be re-embedded for v1 → v2 with paragraph chunking vs window chunking, as `[paragraph, window]`.
""",
             hint="One edited paragraph changes its length, which shifts every later window in that document — so they all get new hashes. Packing several paragraphs per chunk has the same problem; one paragraph per chunk doesn't.",
             starter="""
def window_chunks(docs, size=80):
    raise NotImplementedError
""",
             solution="""
def window_chunks(docs, size=80):
    out = {}
    for d in docs.itertuples():
        words = clean_text(d.text)[0].split()
        for i in range(0, len(words), size):
            out[f"{d.doc_id}#{i // size}"] = " ".join(words[i:i + size])
    return out
""",
             call="[len(plan_update(all_chunks(v1), all_chunks(v2))['embed']), len(plan_update(window_chunks(v1), window_chunks(v2))['embed'])]"),
        dict(title="Keep the index in sync",
             task="""
The vector index is a dict `{chunk_id: vector}`. Write `build_index(chunks)` (embed everything) and `sync(index, old, new)` that applies `plan_update(old, new)` **in place**: embed and upsert the `embed` ids, remove the `delete` ids, and return how many `embed()` calls it made.

Then write `audit(index, docs)` returning `{"orphans": chunks whose doc_id is not in docs, "missing": doc_ids in docs with no chunks}` (both sorted lists). Deleted articles must never be retrievable.

The check builds an index on v1, syncs it to v2, and audits it against v2.
""",
             starter="""
def build_index(chunks):
    raise NotImplementedError


def sync(index, old, new):
    raise NotImplementedError


def audit(index, docs):
    raise NotImplementedError


def sync_report():
    old, new = all_chunks(v1), all_chunks(v2)
    index = build_index(old)
    calls = sync(index, old, new)
    fresh = build_index(new)
    same = set(index) == set(fresh) and all(np.allclose(index[k], fresh[k]) for k in fresh)
    return [calls, len(index), same, audit(index, v2)]
""",
             solution="""
def build_index(chunks):
    return {k: embed(t) for k, t in chunks.items()}


def sync(index, old, new):
    plan = plan_update(old, new)
    for k in plan["delete"]:
        index.pop(k, None)
    for k in plan["embed"]:
        index[k] = embed(new[k])
    return len(plan["embed"])


def audit(index, docs):
    ids = set(docs["doc_id"])
    have = {k.split("#")[0] for k in index}
    return {"orphans": sorted(k for k in index if k.split("#")[0] not in ids), "missing": sorted(ids - have)}


def sync_report():
    old, new = all_chunks(v1), all_chunks(v2)
    index = build_index(old)
    calls = sync(index, old, new)
    fresh = build_index(new)
    same = set(index) == set(fresh) and all(np.allclose(index[k], fresh[k]) for k in fresh)
    return [calls, len(index), same, audit(index, v2)]
""",
             call="sync_report()",
             after="The synced index is identical to a full rebuild — at a fraction of the embedding calls. That equality check is worth running in CI."),
        dict(title="Does freshness matter? Measure recall",
             task="""
Write `recall_at_k(index, chunks, k=3)`: for each question in `questions`, embed it, score every chunk by cosine similarity (vectors are normalised, so a dot product), take the top `k` chunks, and count a hit if any of them belongs to the right `doc_id` **and** contains the question's `answer` text (case-insensitive). Finding the right article with yesterday's content isn't a hit — that's exactly how an assistant quotes an old policy. Return recall as a fraction rounded to 2.

The check compares a **stale** index (v1, never updated) with your **synced** v2 index, and also counts the questions each index gets wrong (`misses` lists them — read them).
""",
             starter="""
def recall_at_k(index, chunks, k=3):
    raise NotImplementedError


def misses(index, chunks, k=3):
    # The questions an index gets wrong, as [question, doc_id].
    out = []
    keys = list(index)
    m = np.array([index[c] for c in keys])
    for q, doc, ans in zip(questions["question"], questions["doc_id"], questions["answer"]):
        top = np.argsort(-(m @ embed(q)), kind="stable")[:k]
        if not any(keys[i].split("#")[0] == doc and ans.lower() in chunks[keys[i]].lower() for i in top):
            out.append([q, doc])
    return out
""",
             solution="""
def recall_at_k(index, chunks, k=3):
    keys = list(index)
    m = np.array([index[c] for c in keys])
    hits = 0
    for q, doc, ans in zip(questions["question"], questions["doc_id"], questions["answer"]):
        top = np.argsort(-(m @ embed(q)), kind="stable")[:k]
        hits += any(keys[i].split("#")[0] == doc and ans.lower() in chunks[keys[i]].lower() for i in top)
    return round(hits / len(questions), 2)


def misses(index, chunks, k=3):
    # The questions an index gets wrong, as [question, doc_id].
    out = []
    keys = list(index)
    m = np.array([index[c] for c in keys])
    for q, doc, ans in zip(questions["question"], questions["doc_id"], questions["answer"]):
        top = np.argsort(-(m @ embed(q)), kind="stable")[:k]
        if not any(keys[i].split("#")[0] == doc and ans.lower() in chunks[keys[i]].lower() for i in top):
            out.append([q, doc])
    return out
""",
             call="[recall_at_k(build_index(all_chunks(v1)), all_chunks(v1)), recall_at_k(build_index(all_chunks(v2)), all_chunks(v2)), len(misses(build_index(all_chunks(v1)), all_chunks(v1))), len(misses(build_index(all_chunks(v2)), all_chunks(v2)))]"),
        dict(title="What does it cost?",
             task="""
Estimate the daily embedding bill. Assume tokens ≈ words × 1.3, a price of `price_per_m` dollars per million tokens, and that the help centre changes like v1 → v2 every day. Write `daily_cost(old, new, price_per_m)` returning `[full rebuild tokens, incremental tokens, full rebuild $ per year, incremental $ per year]` — tokens rounded to whole numbers, dollars rounded to 2 — for a **daily** run. The incremental run only embeds `plan_update(...)["embed"]`.

Then scale it: the check also prices a help centre **5,000 times** larger (multiply tokens by 5,000) at $0.13 per million tokens.
""",
             starter="""
def daily_cost(old, new, price_per_m, scale=1):
    raise NotImplementedError
""",
             solution="""
def daily_cost(old, new, price_per_m, scale=1):
    tokens = lambda texts: round(sum(len(t.split()) for t in texts) * 1.3 * scale)
    full = tokens(new.values())
    inc = tokens(new[k] for k in plan_update(old, new)["embed"])
    per_year = lambda t: round(t / 1e6 * price_per_m * 365, 2)
    return [full, inc, per_year(full), per_year(inc)]
""",
             call="[daily_cost(all_chunks(v1), all_chunks(v2), 0.13), daily_cost(all_chunks(v1), all_chunks(v2), 0.13, scale=5000)]"),
    ],
    present="""
Write a **design note** for the ingestion pipeline:

1. **Flow:** source (help centre API) → clean and redact → chunk → hash → embed changed chunks → upsert/delete in the vector store, run hourly or on webhooks.
2. **Correctness:** deletes and the audit, and the "synced = rebuilt" check.
3. **Quality:** recall@3 stale vs fresh, and the questions the stale index missed.
4. **Cost:** full vs incremental per year, at today's size and at 5,000× — and why paragraph chunking is cheaper to keep fresh.
5. **Safety:** what you redact and why.
""",
    resume=[
        "Built a RAG ingestion pipeline (cleaning, PII redaction, structure-aware chunking, content-hash change detection, vector index upserts/deletes) that keeps an assistant's knowledge base in sync with a changing help centre.",
        "Cut daily re-embedding from N to N chunks with content hashing; showed paragraph chunking re-embeds N× fewer chunks than fixed windows after edits.",
        "Raised retrieval recall@3 from N to N by keeping the index fresh, and added an audit guaranteeing deleted articles are never retrievable.",
    ],
    interview=[
        "Walk me through a RAG ingestion pipeline from source documents to the vector store.",
        "How do you avoid re-embedding everything every day?",
        "How do deletes work in a vector index, and how do you prove a deleted document can't be retrieved?",
        "Fixed-size vs structure-aware chunking: trade-offs for quality and for update cost?",
        "What personal data might be in documents, and where do you remove it?",
        "How do you evaluate retrieval? What is recall@k?",
        "You switch to a new embedding model. What has to happen to the index?",
        "How would you estimate and control embedding costs at scale?",
    ],
    extensions=[
        "Swap the stand-in for a real embedding model (e.g. `sentence-transformers` locally, or an embeddings API) and store vectors in **pgvector**, Chroma or LanceDB.",
        "Trigger ingestion from webhooks (document updated/deleted) instead of a daily diff.",
        "Add metadata filters (product, language, updated_at) and re-rank results with BM25 + vectors.",
        "Track freshness: the time from a document update to its chunks being searchable, with an alert.",
        "Version the index by embedding model and run old and new side by side during a migration.",
    ],
)
