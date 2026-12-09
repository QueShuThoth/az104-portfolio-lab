"""AI-200 Lab Session 02: tune pgvector for speed, recall, filters and connections.

Run from the ai200-lab folder:  python pg_tuning.py <command>
Commands: setup, exact, hnsw [m] [ef_construction], ivfflat, halfvec, filter,
          diskann, pool, sizes

Needs:  $env:PGHOST = terraform output -raw pg_fqdn
        $env:PGUSER = your Entra sign-in name (First 10 minutes, step 4)
Auth:   an Entra token is the password. No password exists on the server.
"""
import os
import statistics
import sys
import time

import psycopg
from azure.identity import DefaultAzureCredential

HOST = os.environ.get("PGHOST")
USER = os.environ.get("PGUSER")
if not HOST or not USER:
    sys.exit("Set PGHOST and PGUSER first (see the steps file).")

TOKEN = DefaultAzureCredential().get_token("https://ossrdbms-aad.database.windows.net/.default").token
CONNINFO = f"host={HOST} user={USER} dbname=vectorlab sslmode=require"
ROWS = 30000
DIM = 384


def connect():
    return psycopg.connect(CONNINFO, password=TOKEN, autocommit=True)


def setup():
    """30,000 random 384-dimension vectors with metadata, 20 query vectors, exact answers."""
    with connect() as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conn.execute("DROP TABLE IF EXISTS items, queries, truth")
        conn.execute(f"""
            CREATE TABLE items (
                id         bigint PRIMARY KEY,
                tenant_id  int NOT NULL,
                category   text NOT NULL,
                created_at timestamptz NOT NULL,
                embedding  vector({DIM}) NOT NULL)""")
        print(f"Generating {ROWS:,} random vectors inside Postgres (about 1 minute)...")
        t = time.perf_counter()
        # The "WHERE g > 0" makes the inner query run once per row, so every vector differs.
        conn.execute(f"""
            INSERT INTO items
            SELECT g,
                   1 + (g % 50),
                   (ARRAY['printer','vpn','email','laptop','password','network','backup','license'])[1 + (g % 8)],
                   now() - (g % 365) * interval '1 day',
                   (SELECT array_agg((random() - 0.5)::real) FROM generate_series(1, {DIM}) WHERE g > 0)::vector
            FROM generate_series(1, {ROWS}) g""")
        conn.execute(f"""
            CREATE TABLE queries AS
            SELECT g AS qid,
                   (SELECT array_agg((random() - 0.5)::real) FROM generate_series(1, {DIM}) WHERE g > 0)::vector({DIM}) AS embedding
            FROM generate_series(1, 20) g""")
        conn.execute("ANALYZE items")
        print(f"  done in {time.perf_counter() - t:.0f} s")

        print("Computing the exact top 10 for each query (no index yet, so this is a full scan)...")
        conn.execute("CREATE TABLE truth (qid int PRIMARY KEY, ids bigint[])")
        for qid, vec in conn.execute("SELECT qid, embedding::text FROM queries").fetchall():
            ids = [r[0] for r in conn.execute(
                "SELECT id FROM items ORDER BY embedding <=> %s::vector LIMIT 10", (vec,)).fetchall()]
            conn.execute("INSERT INTO truth VALUES (%s, %s)", (qid, ids))
        print("Ready: items, queries and truth tables exist.")


def load_queries(conn):
    rows = conn.execute("SELECT q.qid, q.embedding::text, t.ids FROM queries q JOIN truth t USING (qid) ORDER BY qid")
    return rows.fetchall()


def measure(conn, label, session_sql=(), sql="SELECT id FROM items ORDER BY embedding <=> %s::vector LIMIT 10"):
    """Average latency and recall@10 over the 20 queries, compared with the exact answers."""
    for s in session_sql:
        conn.execute(s)
    times, recalls = [], []
    for _, vec, truth in load_queries(conn):
        params = (vec,) * sql.count("%s")
        t = time.perf_counter()
        got = [r[0] for r in conn.execute(sql, params).fetchall()]
        times.append((time.perf_counter() - t) * 1000)
        recalls.append(len(set(got) & set(truth)) / 10)
    print(f"  {label:38} avg {statistics.mean(times):7.1f} ms   recall@10 {statistics.mean(recalls):5.0%}")


def plan_of(conn, vec, sql="SELECT id FROM items ORDER BY embedding <=> %s::vector LIMIT 10"):
    params = (vec,) * sql.count("%s")
    lines = [r[0] for r in conn.execute("EXPLAIN (ANALYZE, COSTS OFF) " + sql, params).fetchall()]
    return "\n".join("    " + line for line in lines)


def drop_vector_indexes(conn):
    for (name,) in conn.execute("""
            SELECT indexname FROM pg_indexes
            WHERE tablename = 'items' AND indexdef ~* 'using (hnsw|ivfflat|diskann)'""").fetchall():
        conn.execute(f"DROP INDEX {name}")


def exact():
    with connect() as conn:
        drop_vector_indexes(conn)
        vec = load_queries(conn)[0][1]
        print("Query plan with NO vector index:")
        print(plan_of(conn, vec))
        measure(conn, "Exact search (full scan)")


def hnsw(m=16, efc=64):
    with connect() as conn:
        drop_vector_indexes(conn)
        conn.execute("SET maintenance_work_mem = '256MB'")
        print(f"Building HNSW index, m={m}, ef_construction={efc} ...")
        t = time.perf_counter()
        conn.execute(f"CREATE INDEX items_hnsw ON items USING hnsw (embedding vector_cosine_ops) "
                     f"WITH (m = {m}, ef_construction = {efc})")
        size = conn.execute("SELECT pg_size_pretty(pg_relation_size('items_hnsw'))").fetchone()[0]
        print(f"  built in {time.perf_counter() - t:.0f} s, index size {size}")
        vec = load_queries(conn)[0][1]
        print("Query plan:")
        print(plan_of(conn, vec))
        for ef in (10, 40, 100, 200):
            measure(conn, f"HNSW hnsw.ef_search = {ef}", [f"SET hnsw.ef_search = {ef}"])
        conn.execute("RESET hnsw.ef_search")


def ivfflat():
    with connect() as conn:
        drop_vector_indexes(conn)
        conn.execute("SET maintenance_work_mem = '256MB'")
        lists = ROWS // 1000  # rule of thumb for under 1M rows: rows / 1000
        print(f"Building IVFFlat index, lists={lists} (build it AFTER the data is loaded) ...")
        t = time.perf_counter()
        conn.execute(f"CREATE INDEX items_ivf ON items USING ivfflat (embedding vector_cosine_ops) WITH (lists = {lists})")
        size = conn.execute("SELECT pg_size_pretty(pg_relation_size('items_ivf'))").fetchone()[0]
        print(f"  built in {time.perf_counter() - t:.0f} s, index size {size}")
        for probes in (1, 3, 10):
            measure(conn, f"IVFFlat ivfflat.probes = {probes}", [f"SET ivfflat.probes = {probes}"])
        drop_vector_indexes(conn)
        print("IVFFlat index dropped again.")


def halfvec():
    with connect() as conn:
        drop_vector_indexes(conn)
        conn.execute("SET maintenance_work_mem = '256MB'")
        conn.execute("CREATE INDEX items_hnsw ON items USING hnsw (embedding vector_cosine_ops)")
        conn.execute(f"CREATE INDEX items_hnsw_half ON items USING hnsw ((embedding::halfvec({DIM})) halfvec_cosine_ops)")
        for (name, size) in conn.execute("""
                SELECT indexname, pg_size_pretty(pg_relation_size(indexname::regclass))
                FROM pg_indexes WHERE indexname IN ('items_hnsw', 'items_hnsw_half')""").fetchall():
            print(f"  {name:18} {size}")
        measure(conn, "HNSW full precision (vector)", ["SET hnsw.ef_search = 100"])
        measure(conn, "HNSW half precision (halfvec)", ["SET hnsw.ef_search = 100"],
                sql=f"SELECT id FROM items ORDER BY embedding::halfvec({DIM}) <=> %s::halfvec({DIM}) LIMIT 10")
        conn.execute("DROP INDEX items_hnsw_half")
        print("Half-precision index dropped; the normal HNSW index stays for Part 4.")


def filter_demo():
    sql = "SELECT id FROM items WHERE tenant_id = 7 ORDER BY embedding <=> %s::vector LIMIT 10"
    with connect() as conn:
        if not conn.execute("SELECT 1 FROM pg_indexes WHERE indexname = 'items_hnsw'").fetchone():
            print("Building the HNSW index first ...")
            conn.execute("SET maintenance_work_mem = '256MB'")
            conn.execute("CREATE INDEX items_hnsw ON items USING hnsw (embedding vector_cosine_ops)")
        conn.execute("DROP INDEX IF EXISTS items_tenant")
        vec = load_queries(conn)[0][1]

        conn.execute("SET hnsw.ef_search = 40")
        conn.execute("SET hnsw.iterative_scan = off")
        n = len(conn.execute(sql, (vec,)).fetchall())
        print(f"1) HNSW + WHERE tenant_id = 7, iterative scan OFF : {n} rows (asked for 10)")
        print(plan_of(conn, vec, sql))

        conn.execute("SET hnsw.iterative_scan = relaxed_order")
        n = len(conn.execute(sql, (vec,)).fetchall())
        print(f"2) Same, hnsw.iterative_scan = relaxed_order      : {n} rows")

        conn.execute("SET hnsw.iterative_scan = off")
        conn.execute("CREATE INDEX items_tenant ON items (tenant_id)")
        conn.execute("ANALYZE items")
        n = len(conn.execute(sql, (vec,)).fetchall())
        print(f"3) Iterative scan off again, B-tree on tenant_id   : {n} rows")
        print(plan_of(conn, vec, sql))


def diskann():
    with connect() as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS pg_diskann")
        drop_vector_indexes(conn)
        conn.execute("SET maintenance_work_mem = '256MB'")
        print("Building DiskANN index ...")
        t = time.perf_counter()
        conn.execute("CREATE INDEX items_diskann ON items USING diskann (embedding vector_cosine_ops)")
        size = conn.execute("SELECT pg_size_pretty(pg_relation_size('items_diskann'))").fetchone()[0]
        print(f"  built in {time.perf_counter() - t:.0f} s, index size {size}")
        for lv in (20, 100):
            measure(conn, f"DiskANN diskann.l_value_is = {lv}", [f"SET diskann.l_value_is = {lv}"])


def pool():
    from psycopg_pool import ConnectionPool
    vec = None
    with connect() as conn:
        vec = load_queries(conn)[0][1]
    sql = "SELECT id FROM items WHERE tenant_id = 7 ORDER BY embedding <=> %s::vector LIMIT 10"

    t = time.perf_counter()
    for _ in range(20):
        with connect() as conn:  # new TCP + TLS + sign-in every time
            conn.execute(sql, (vec,)).fetchall()
    fresh = (time.perf_counter() - t) * 1000 / 20

    with ConnectionPool(CONNINFO, kwargs={"password": TOKEN, "autocommit": True}, min_size=2, max_size=4) as p:
        p.wait()
        t = time.perf_counter()
        for _ in range(20):
            with p.connection() as conn:  # borrowed from the pool, already signed in
                conn.execute(sql, (vec,)).fetchall()
        pooled = (time.perf_counter() - t) * 1000 / 20

    print(f"  New connection per query : {fresh:7.1f} ms per query")
    print(f"  Connection pool (reuse)  : {pooled:7.1f} ms per query")


def sizes():
    with connect() as conn:
        for name in ("shared_buffers", "work_mem", "maintenance_work_mem", "effective_cache_size", "max_connections"):
            value = conn.execute("SHOW " + name).fetchone()[0]
            print(f"  {name:22} {value}")
        print("  ---")
        heap = conn.execute("SELECT pg_size_pretty(pg_table_size('items'))").fetchone()[0]
        print(f"  {'items table (heap)':22} {heap}")
        for name, size in conn.execute("""
                SELECT indexname, pg_size_pretty(pg_relation_size(indexname::regclass))
                FROM pg_indexes WHERE tablename = 'items'""").fetchall():
            print(f"  {name:22} {size}")
        print("  ---")
        ver = conn.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'").fetchone()[0]
        print(f"  pgvector version: {ver}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "hnsw":
        args = [int(a) for a in sys.argv[2:4]]
        hnsw(*args)
    elif cmd in ("setup", "exact", "ivfflat", "halfvec", "filter", "diskann", "pool", "sizes"):
        {"setup": setup, "exact": exact, "ivfflat": ivfflat, "halfvec": halfvec, "filter": filter_demo,
         "diskann": diskann, "pool": pool, "sizes": sizes}[cmd]()
    else:
        sys.exit("Usage: python pg_tuning.py setup|exact|hnsw [m] [ef_construction]|ivfflat|halfvec|filter|diskann|pool|sizes")