# Session 27 — 2026-12-07

**Goal (one thing):** Load the RAG chunks into Azure Database for PostgreSQL with pgvector, ask both stores the same questions, and decide which one the app keeps
**Time:** about 12:48 to 2:05 PM
**Recording:** none (Dev Diary only from this session on)

## What I did
- Created `postgres.tf`: Postgres flexible server on Burstable B1ms, version 17, 32 GiB, Entra-only sign-in (password auth off), me as Entra admin, `azure.extensions = VECTOR`, and a firewall rule for my laptop's IP only. Everything sits behind `enable_postgres` in `today.auto.tfvars`
- Created `pg_compare.py` with three commands: `load`, `ask` and `explain`
- Sensitive values (my sign-in name and IP) come from `TF_VAR_` environment variables, never files
- Final server: `psql-rag-cus-<suffix>` in Central US, after two regions refused (see What broke)
- Verify:
  - Part 1: Postgres 17, Standard_B1ms, Entra Enabled, Passwords Disabled, `VECTOR` allowed
  - Part 2: copied all 170 chunks from Cosmos DB into Postgres in 0.7 s, embeddings included (no re-embedding, no model calls), HNSW index built, 2.9 MB on disk
  - Part 3: two questions on both stores. Same similarity scores to three decimals and the same sources in the same order. Query time from my laptop: Cosmos DB about 125 ms, Postgres about 35 ms
  - Part 4: the planner picked a sequential scan (estimated cost about 15). Forced onto the HNSW index it estimated about 343. At 170 rows a full scan is cheaper
  - Part 5: decision below
- Turned Postgres off with `enable_postgres = false` so it stops billing

## Decision: Cosmos DB stays
- **Cost:** Cosmos DB free tier is $0 at this size; Postgres B1ms is about $16 a month if left running
- **Fit:** the chunks are already JSON documents the worker and the change-feed function use. Postgres would need its own change pipeline
- **When Postgres wins:** the data is already relational, or you want SQL joins and filters next to the vector search in one query

## What broke
- **Skipped the environment variables step.** The first plan failed with "expected principal_name to not be an empty string." The `TF_VAR_` values have to be set in every new terminal
- **A surprise "1 to change" on the function app.** `azapi_resource.func` showed `serverFarmId` with different capitalization (`serverfarms` vs `serverFarms`). Harmless, and it shows up on every apply
- **East US refused Postgres entirely:** 400 `ParameterOutOfRange`, "The value of the 'Version' should be in: []". An empty list means Postgres isn't offered to my subscription in that region at all. Moved with `TF_VAR_pg_location`
- **East US 2 refused the size:** `SkuNotAvailable` for B1ms after a two-minute create
- **The failed server's name stayed reserved.** The East US 2 attempt left nothing to delete (`ResourceNotFound`, and the server list was empty), but Azure still said the name existed in East US 2 and couldn't be reused in Central US. Fixed by renaming to `psql-rag-cus-<suffix>`
- **My region check printed nothing.** Parentheses in `--query` break `az` on Windows (known issue, I should have avoided it)
- **The `explain` output flooded the screen.** The plan's sort line prints the whole 1,536-number query vector. Filtered with `Select-String "Planner|switched|Scan|Limit"`
- **Turning it off hung on the Entra admin.** Destroying the admin resource ran over 15 minutes. Stopped it with Ctrl+C, removed the admin from state with `terraform state rm`, and applied again. Deleting the server took the admin with it

## What I learned
- New pay-as-you-go subscriptions can be blocked from a service or a size per region. Read the error: an empty version list means the service is restricted; `SkuNotAvailable` means just that size is
- A failed create can hold a resource name for a while even after the resource is gone. Changing the name is faster than waiting
- `terraform state rm` stops Terraform tracking a resource without deleting it in Azure. Useful when a child resource is stuck and deleting its parent removes it anyway
- Same vectors and the same distance function give the same results in any store. The choice comes down to cost, fit and operations
- An index existing doesn't mean it gets used. The query plan tells you, and at small row counts a full scan wins
- Entra-only sign-in means there's no admin password anywhere to leak

## Azure cost check
- Postgres B1ms was up about 30 minutes: a cent or two. Everything else stayed up for Session 28 (registry about 1 cent an hour, Service Bus about 1.4 cents an hour). List-price estimates
- rag-app resource group after turning Postgres off: 19 rows, no Postgres. That count includes the Smart Detection action group and the Failure Anomalies rule, which Terraform doesn't track

## Next session's goal
- Session 28: bring the hub-and-spoke lab back up, add Spoke 1 subnets for Container Apps and private endpoints, and five private DNS zones (lab root, before Session 29)
