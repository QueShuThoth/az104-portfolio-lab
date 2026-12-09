# AI-200 Lab, Session 2: pgvector tuning for recall, speed, filters and connections

**Date:** Dec 9
**Where:** `ai200-lab` (its own Terraform state, separate from the AZ Lab)

## What I did
- Provisioned an Azure Database for PostgreSQL Flexible Server (Postgres 17, Burstable `B_Standard_B1ms`, 32 GiB P4 storage, Central US, password auth disabled, Entra ID admin only, firewall restricted to my laptop IP, `azure.extensions` set to `VECTOR,PG_DISKANN`) with a `vectorlab` database
- Generated 30,000 random 384-dimension vectors with tenant and category metadata plus 20 query vectors and exact top-10 ground truth
- Benchmarked exact sequential scan vs. HNSW (`ef_search` 10 to 200), IVFFlat (`lists = 30`, `probes` 1 to 10), `halfvec` half-precision HNSW, filtered RAG search (`WHERE tenant_id = 7`) with and without `hnsw.iterative_scan` and a B-tree index, and Microsoft's `pg_diskann` (`diskann.l_value_is` 20 and 100)
- Measured connection creation overhead vs. client-side connection pooling (`psycopg_pool`) and inspected B1ms memory and connection limits
- Destroyed all 7 resources and verified the subscription cost check

## Verify
- Apply: `Apply complete! Resources: 7 added, 0 changed, 0 destroyed.` (`VECTOR,PG_DISKANN` accepted in 13 s)
- **Part 1, setup:** 30,000 384-dimension vectors generated in 4 s; `items`, `queries`, and `truth` tables created
- **Part 2, exact baseline (no index):** `Seq Scan on items` (30,000 rows), server `Execution Time: 24.104 ms`, client avg **46.0 ms**, **recall@10 100%**
- **Part 3, HNSW (`m = 16`, `ef_construction = 64`):** server `Execution Time: 2.303 ms` (over 10x faster on server). Client avg and recall across `hnsw.ef_search`:
  - `ef_search = 10`: 23.7 ms, 7% recall@10
  - `ef_search = 40`: 31.1 ms, 16% recall@10
  - `ef_search = 100`: 27.5 ms, 26% recall@10
  - `ef_search = 200`: 29.8 ms, 44% recall@10
- **Part 4, IVFFlat (`lists = 30`):** built after data load in **4 s**, size **47 MB**. Client avg and recall across `ivfflat.probes`:
  - `probes = 1`: 30.1 ms, 10% recall@10
  - `probes = 3`: 30.2 ms, 20% recall@10
  - `probes = 10`: 34.1 ms, 48% recall@10
- **Part 5, halfvec:** `items_hnsw` **59 MB** vs. `items_hnsw_half` **33 MB** (about 44% smaller). At `hnsw.ef_search = 100`: full precision **28.5 ms / 32%** vs. halfvec **28.5 ms / 34%**
- **Part 6, filtered search (`WHERE tenant_id = 7`, `LIMIT 10`):**
  - `hnsw.iterative_scan = off` (`ef_search = 40`): returned **1 row** (`Index Scan using items_hnsw`, 2.298 ms), showing over-filtering
  - `hnsw.iterative_scan = relaxed_order`: returned **10 rows**
  - B-tree added on `tenant_id` (`items_tenant`) with iterative scan off: planner still picked `items_hnsw`, dropped 39 candidates (`Rows Removed by Filter: 39`, 2.280 ms), and returned **1 row**
- **Part 7, DiskANN (`pg_diskann`):** built in **42 s**, size **58 MB**. `diskann.l_value_is = 20`: **25.4 ms / 10%**; `diskann.l_value_is = 100`: **29.8 ms / 34%**
- **Part 8, connection pooling:** new connection per query **243.5 ms** vs. pooled reuse **44.6 ms** (5.5x faster, saving about 199 ms per query)
- **Part 9, sizes (B1ms, pgvector 0.8.7):** `shared_buffers = 256MB`, `work_mem = 4MB`, `maintenance_work_mem = 97MB`, `effective_cache_size = 1792MB`, `max_connections = 50`; `items` heap **47 MB**, `items_pkey` **672 kB**, `items_tenant` **216 kB**, `items_diskann` **58 MB**
- Destroy: `Destroy complete! Resources: 7 destroyed.` (Entra admin 11 s with no hang, Postgres server 1m 3s, resource group 11 s)

## What broke
- Nothing broke during apply, Parts 1 to 9, or destroy. Setting `pg_location = "centralus"` up front avoided the East US capacity restriction hit in the earlier RAG lab, and both HNSW and `PG_DISKANN` ran cleanly
- In Part 6 step 3, adding a B-tree index on `tenant_id` did not cause the planner to switch away from `items_hnsw` at 30,000 rows (`Rows Removed by Filter: 39`, 1 row returned). That is expected cost-based planner behavior and shows why `hnsw.iterative_scan` exists
- Caught before commit: `ai200-lab/handoff/` was untracked and contains personal schedule notes, so `handoff/` was added to `ai200-lab/.gitignore` before staging
- Terminal screenshots contain subscription and Entra object IDs in Terraform resource paths; kept out of this log and all committed files

## What I learned
- `hnsw.ef_search` is a query-time setting (per session or `SET LOCAL` per transaction, no index rebuild); `m` and `ef_construction` are build-time settings that require rebuilding the index
- IVFFlat must be built after loading data because its clusters (`lists`, roughly `rows / 1000` under 1M rows) are computed from rows present at build time; `ivfflat.probes` is the query-time recall knob
- An expression index on `embedding::halfvec(n)` cuts HNSW memory almost in half (2 bytes per dimension vs. 4) with nearly identical recall, and queries must use the same `::halfvec(n)` cast to hit it
- Post-filtering an HNSW scan with a metadata predicate causes over-filtering (fewer than `LIMIT` rows). On pgvector 0.8, `hnsw.iterative_scan = relaxed_order` keeps scanning until `LIMIT` is satisfied; for very selective multi-tenant filters, partial indexes, table partitioning, or a B-tree with exact distance are the other patterns
- `pg_diskann` is Microsoft's Azure PostgreSQL vector index built for 1M+ rows with product quantization, tuned at query time via `diskann.l_value_is`, with iterative filtered search enabled by default
- Connection pooling cuts per-query latency by avoiding repeated TCP, TLS, and Entra authentication handshakes and protects low `max_connections` limits. Built-in PgBouncer runs on port 6432 (transaction mode default) on General Purpose and Memory Optimized tiers, not on Burstable
- Vector indexes stay fast only while they fit in RAM (`shared_buffers`); at 30k rows a single index was already 58 to 59 MB against 256 MB `shared_buffers`. Scale memory, shrink the index (`halfvec` or DiskANN), or both, and raise `maintenance_work_mem` to speed up index builds

## Azure cost check
- `az group list`: only `azure-signup-rg` and `NetworkWatcherRG`. Nothing left billing
- Burstable B1ms plus 32 GiB P4 storage, up about 20 minutes: roughly 1 to 2 cents (list-price estimate)

## Next
- AI-200 Lab, Session 3: Azure Managed Redis (cache-aside, TTL, invalidation, eviction, RediSearch vector index, semantic cache, Entra auth)
