# AI-200 Lab, Session 3: Azure Managed Redis for caching, vector search and semantic caching

**Date:** Dec 9
**Where:** `ai200-lab` (its own Terraform state, separate from the AZ Lab)

## What I did
- Verified `Azure_Managed_Redis_Balanced_B0` retail pricing in East US via the Azure Retail Prices API (`$0.016` per node-hour) before provisioning
- Provisioned Azure Managed Redis (`Balanced_B0`, high availability off, `EnterpriseCluster`, `NoEviction`, `RediSearch` module, TLS only on port 10000, access keys disabled) and assigned my Entra ID account data access
- Tested Entra ID authentication (`redis-entraid`), cache-aside with a 30-second TTL, expiration (`SET EX`, `TTL`, `EXPIRE`, `PERSIST`), and invalidation (delete on write and versioned keys)
- Built a RediSearch HNSW vector index for unfiltered and pre-filtered KNN search, plus a semantic cache for reworded questions
- Cleaned up demo indexes and keys, destroyed all 4 resources, and verified the subscription cost check

## Verify
- Apply: `Apply complete! Resources: 4 added, 0 changed, 0 destroyed.` (Managed Redis created in 7m 18s, Entra data access policy assignment in 12 s)
- **Part 1, ping (Entra auth):** `PING -> True`, `Keys in the database: 0` (port 10000, TLS, no access keys)
- **Part 2, cache-aside:** `call 1: MISS` **915.2 ms** vs. `call 2: HIT` **32.9 ms** and `call 3: HIT` **32.5 ms** (about 28x faster); `TTL left on summary:contoso: 30 s`
- **Part 3, expiration (`ttl`):** `otp:demo` (`SET ... EX 5`) counted down `5 s` to `3 s` to `1 s` to `None` (`TTL -2`); `config:demo` showed `TTL -1` (no expiry), `60` after `EXPIRE 60`, and `-1` after `PERSIST`
- **Part 4, invalidation (`invalidate`):**
  - Delete on write: `next read: MISS 885 ms, open = 13 (fresh)`
  - Versioned keys: `INCR ver:fabrikam` switched readers to `summary:fabrikam:v1` with a 300 s TTL
- **Part 5, RediSearch vector search (`vector`):** `FT.CREATE idx:kb` (HNSW, `FLOAT32`, `DIM 4`, `COSINE`) on 8 articles for `"my printer won't connect to the network"`:
  - Top 3, no filter: `0.050` Printer shows offline (`[hardware]`), `0.111` Paper jam in tray 2 (`[hardware]`), `0.126` Scanner to email not sending (`[hardware]`)
  - Top 3, pre-filtered `(@category:{network})`: `0.523` Wi-Fi slow in conference room (`[network]`), `0.628` VPN drops every hour (`[network]`)
- **Part 6, semantic cache (`semcache`, cosine threshold 0.05):**
  - `"How do I reset my password?"`: **CACHE MISS** (called simulated model, cached for 1 hour)
  - `"I forgot my password, how do I change it?"`: **CACHE HIT** (returned cached password-reset answer with no model call and no tokens)
  - `"The VPN won't connect"`: **CACHE MISS** (called simulated model, cached for 1 hour)
- **Part 7, cleanup:** `Indexes and demo keys removed. Keys left: 0`
- Destroy: `Destroy complete! Resources: 4 destroyed.` (access policy 11 s, Managed Redis 1m 55s, resource group 11 s)

## What broke
- **Part 5 `KeyError: 2` in `knn()`:** `pip` installed `redis` 8.2.0, which switched `DEFAULT_RESP_VERSION` from 2 (RESP2) to 3 (RESP3). Under RESP3, `FT.SEARCH` returns a dictionary instead of the flat list expected by `knn()` and `semcache()`. Fixed by passing `protocol=2` to `redis.Redis(...)` in `redis_lab.py`; both `vector` and `semcache` then ran cleanly
- Terminal screenshots show subscription and Entra object IDs in Terraform resource paths; kept out of this log and all committed files

## What I learned
- Four Azure Managed Redis tiers: Memory Optimized (8 GB/vCPU, lowest cost per GB), Balanced (4:1, default), Compute Optimized (2:1, highest throughput), and Flash Optimized (tiers cold data to NVMe, RedisJSON only, no RediSearch vector search)
- Modules (on Redis 7.4) and clustering policy (OSS vs. Enterprise) are fixed at creation and require rebuilding if picked wrong
- RediSearch requires Enterprise or Non-clustered clustering (not OSS, the default) and `NoEviction`. Because `NoEviction` rejects writes when full instead of evicting keys, setting TTLs on cached items is mandatory
- High availability off halves cost (`$0.016/hr` vs. `$0.032/hr` on Balanced B0 in East US) with no SLA and possible data loss during maintenance (dev/test only). HA can be turned on later, never off
- Cache-aside puts read and fill logic in the application. Delete on write is the simplest invalidation fix; versioned keys (`INCR`) avoid stale reads when many keys depend on one update
- Eviction policies: `volatile-lru` (Azure default without RediSearch) only evicts keys with a TTL; `allkeys-lru` evicts any key; `noeviction` errors on writes when full
- RediSearch tag filters (`@category:{network}`) run as pre-filters before KNN ranking, avoiding the post-filtering row loss seen in HNSW without iterative scan. Semantic caching pairs vector similarity with a distance threshold to skip redundant LLM calls and save tokens

## Azure cost check
- `az group list`: only `azure-signup-rg` and `NetworkWatcherRG`. Nothing left billing
- Verified `Balanced_B0` non-HA retail rate in East US: `$0.016/hour`. Cache was up about 17 minutes: about 1 cent or less (check Cost Management tomorrow to confirm)

## Next
- AI-200 Lab, Session 4: Azure Kubernetes Service (AKS) manifests, ConfigMap, Secret, probes, LoadBalancer Service, scaling, rollout/rollback, and troubleshooting
