"""Session 27: the same vector search in Cosmos DB and in Postgres with pgvector.

Usage:
  python pg_compare.py load               copy every chunk from Cosmos into Postgres, build the HNSW index
  python pg_compare.py ask "question"     run one question against both stores, side by side
  python pg_compare.py explain            show how Postgres runs the search (index or full scan)

No passwords: DefaultAzureCredential gets a Microsoft Entra token from your az login, and the
token is the Postgres password. Tokens last up to an hour, so each run gets a fresh one.
Needs these environment variables (set in the steps): OPENAI_ENDPOINT, COSMOS_ENDPOINT,
PGHOST, PGUSER.
"""
import os
import sys
import time

import psycopg
from azure.cosmos import CosmosClient
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from openai import OpenAI

TOP_K = 5
DB = "ragdb"

credential = DefaultAzureCredential()


def pg_connect(dbname):
    token = credential.get_token("https://ossrdbms-aad.database.windows.net/.default").token
    return psycopg.connect(
        host=os.environ["PGHOST"],
        user=os.environ["PGUSER"],  # your Entra sign-in name; must match the admin exactly
        password=token,
        dbname=dbname,
        sslmode="require",
        autocommit=True,
    )


def cosmos_chunks():
    return (
        CosmosClient(os.environ["COSMOS_ENDPOINT"], credential=credential)
        .get_database_client("ragdb")
        .get_container_client("chunks")
    )


def as_vector(values):
    """pgvector reads a vector from text like '[0.1,0.2,...]'."""
    return "[" + ",".join(f"{v:.8f}" for v in values) + "]"


def load():
    # 1. Make the database. Created by you, so you own it and can create tables in it.
    with pg_connect("postgres") as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB,)).fetchone():
            conn.execute(f"CREATE DATABASE {DB}")
            print(f"created database {DB}")

    # 2. Read every chunk, embeddings included, from Cosmos
    started = time.perf_counter()
    rows = list(cosmos_chunks().query_items(
        "SELECT c.id, c.source, c.session, c.heading, c.text, c.embedding FROM c",
        enable_cross_partition_query=True,
    ))
    print(f"read {len(rows)} chunks from Cosmos in {time.perf_counter() - started:.1f}s")

    # 3. Table, rows, then the index
    with pg_connect(DB) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS chunks (
                id        text PRIMARY KEY,
                source    text NOT NULL,
                session   int,
                heading   text,
                body      text,
                embedding vector(1536) NOT NULL  -- text-embedding-3-small has 1536 dimensions
            )""")
        started = time.perf_counter()
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO chunks (id, source, session, heading, body, embedding)
                   VALUES (%s, %s, %s, %s, %s, %s::vector)
                   ON CONFLICT (id) DO UPDATE SET source = EXCLUDED.source, session = EXCLUDED.session,
                       heading = EXCLUDED.heading, body = EXCLUDED.body, embedding = EXCLUDED.embedding""",
                [(r["id"], r["source"], r.get("session"), r.get("heading"), r["text"], as_vector(r["embedding"]))
                 for r in rows],
            )
        print(f"wrote {len(rows)} rows to Postgres in {time.perf_counter() - started:.1f}s")

        # HNSW = Hierarchical Navigable Small World, a graph index for approximate nearest neighbours.
        # vector_cosine_ops makes it serve the <=> (cosine distance) operator, the same metric Cosmos uses.
        started = time.perf_counter()
        conn.execute("CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw ON chunks USING hnsw (embedding vector_cosine_ops)")
        conn.execute("ANALYZE chunks")
        print(f"HNSW index ready in {time.perf_counter() - started:.1f}s")
        total = conn.execute("SELECT count(*), pg_size_pretty(pg_total_relation_size('chunks')) FROM chunks").fetchone()
        print(f"Postgres now holds {total[0]} chunks, {total[1]} on disk")


def ask(question):
    ai = OpenAI(
        base_url=os.environ["OPENAI_ENDPOINT"] + "/openai/v1/",
        api_key=get_bearer_token_provider(credential, "https://cognitiveservices.azure.com/.default"),
    )
    q_vec = ai.embeddings.create(model="text-embedding-3-small", input=question).data[0].embedding
    print("Question:", question, "\n")

    # Cosmos: VectorDistance with the cosine metric returns similarity (1 = identical)
    container = cosmos_chunks()
    cosmos_sql = (
        f"SELECT TOP {TOP_K} c.source, c.heading, VectorDistance(c.embedding, @q) AS score "
        "FROM c ORDER BY VectorDistance(c.embedding, @q)"
    )
    params = [{"name": "@q", "value": q_vec}]
    list(container.query_items(cosmos_sql, parameters=params, enable_cross_partition_query=True))  # warm-up
    started = time.perf_counter()
    cosmos_hits = list(container.query_items(cosmos_sql, parameters=params, enable_cross_partition_query=True))
    cosmos_ms = (time.perf_counter() - started) * 1000

    # Postgres: <=> is cosine DISTANCE (0 = identical), so 1 - distance gives the same similarity
    pg_sql = (
        "SELECT source, heading, 1 - (embedding <=> %s::vector) AS score "
        "FROM chunks ORDER BY embedding <=> %s::vector LIMIT %s"
    )
    vec = as_vector(q_vec)
    with pg_connect(DB) as conn:
        conn.execute(pg_sql, (vec, vec, TOP_K)).fetchall()  # warm-up
        started = time.perf_counter()
        pg_hits = conn.execute(pg_sql, (vec, vec, TOP_K)).fetchall()
        pg_ms = (time.perf_counter() - started) * 1000

    print(f"{'Cosmos DB':<44}| Postgres + pgvector")
    for i in range(TOP_K):
        c = cosmos_hits[i] if i < len(cosmos_hits) else None
        p = pg_hits[i] if i < len(pg_hits) else None
        left = f"{c['score']:.3f} {c['source']:<20} {c['heading'][:16]:<16}" if c else ""
        right = f"{p[2]:.3f} {p[0]:<20} {(p[1] or '')[:16]}" if p else ""
        print(f"{left:<44}| {right}")
    same = [c["source"] for c in cosmos_hits] == [p[0] for p in pg_hits]
    print(f"\nquery time: Cosmos {cosmos_ms:.0f} ms, Postgres {pg_ms:.0f} ms (round trip from this laptop)")
    print("same order of sources in both:", "yes" if same else "no (HNSW is approximate, close scores can swap)")


def explain():
    with pg_connect(DB) as conn:
        vec = conn.execute("SELECT embedding::text FROM chunks LIMIT 1").fetchone()[0]
        sql = "EXPLAIN SELECT id FROM chunks ORDER BY embedding <=> %s::vector LIMIT 5"
        print("Planner's own choice:")
        for (line,) in conn.execute(sql, (vec,)):
            print("  ", line)
        conn.execute("SET enable_seqscan = off")  # this session only: forbid the full scan
        print("\nWith full scans switched off:")
        for (line,) in conn.execute(sql, (vec,)):
            print("  ", line)


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "ask"
    if command == "load":
        load()
    elif command == "explain":
        explain()
    else:
        ask(" ".join(sys.argv[2:]) or "What broke when I added the VPN gateway?")
