# Session 26 — 2026-11-23, finished 2026-12-07

**Goal (one thing):** Send traces from the API, the worker and the function to one keyless Application Insights with OpenTelemetry, follow one question through every hop, and chart token use with KQL
**Time:** evening, about 5:30 to 6:35 PM
**Recording:** webcam ✅ · screen ✅ (paused during the long apply)

## What I did
- Committed and pushed Session 25 first (cc12af4)
- Created `monitoring.tf` (workspace-based Application Insights `appi-rag-eus`, local auth off, 1 GB daily cap, Monitoring Metrics Publisher role for the app identity) and `uploads/session-26-tracing.md`
- Replaced nine files: `providers.tf`, `containerapps.tf`, `messaging.tf`, `functions.tf`, `api/app.py`, `api/requirements.txt`, `worker/worker.py`, `worker/requirements.txt`, `today.auto.tfvars` (api v4, worker v2)
- `terraform validate`: success
- Built both images with ACR Tasks: `rag-api:v4` and `rag-worker:v2`, both successful
- `terraform plan` checked out; started `terraform apply`
- Stopped the apply with Ctrl+C and ran the end-of-day `terraform destroy` so nothing bills while the laptop is away

## What broke
- `azurerm_application_insights.rag` sat at "Still creating..." for over 42 minutes. Application Insights normally creates in under a minute, so this was a hang, not a slow deploy. Cause not found yet; with the laptop going in at 7 PM I stopped the apply and tore down instead of debugging
- Verify parts 1 to 7 (traffic, end-to-end transaction, Application Map, KQL for time, tokens and function logs) not run

## What I learned
- Know the normal duration of each resource; when one runs far past it, stop and investigate instead of waiting it out
- Interrupting an apply can leave a resource in Azure that isn't in Terraform state; the end-of-day steps include deleting leftovers by hand if the resource group won't delete
- Workspace-based Application Insights writes into the existing Log Analytics workspace, so the first 5 GB a month cost nothing; the daily cap is the FinOps guard rail
- Image builds come before the plan, because new revisions need their images to exist

## Azure cost check
- Ran the end-of-day `terraform destroy` on rag-app (Cosmos took about 8 minutes, Container Apps environment a few more). Lab root not up (Session 28 not reached)
- Cost: under a cent for two image builds; the whole day stays within the plan's estimate (list-price estimate)


---

## Dec 7: rebuild, root cause, verify (not recorded)
**Time:** about 10:50 AM to 12:45 PM

### What I did
- Leftover check clean, then rebuilt rag-app from scratch (new suffix `23aud`): ACR + App Insights first with `-target`, images `rag-api:v4` and `rag-worker:v2`, full apply (43 added)
- Restored the data: chunks container, `ingest.py` (164 chunks from 32 files), the Session 25 Key Vault secret and App Configuration keys, API revision restart, function zip deploy
- Verify parts 1 to 7 all passed:
  - Local auth off on Application Insights, ingestion mode LogAnalytics
  - Three questions answered by `v4`
  - End-to-end transaction shows `rag.embed`, `rag.vector_search` and `rag.chat`; one question took 1.4 s
  - Application Map shows `rag-api` and `rag-worker` with lines to Cosmos DB, Foundry, Service Bus, Storage, App Configuration and Key Vault
  - KQL: `rag.chat` averages about 2.2 s and is the slowest step; Cosmos DB calls are near the bottom
  - KQL: 579 to 1,031 tokens per question on gpt-5-mini
  - KQL: the function wrote summaries, and skipped `session-26.md` as "unchanged" when its text hash matched (no model call)

### What broke
- **The App Insights hang (root cause found).** Turned on `TF_LOG=DEBUG` and read the log. Terraform was polling forever for an alert rule named "Failure Anomalies - appi-rag-eus" and getting 404 back. The cause was the `application_insights { disable_generated_rule = true }` block added to `providers.tf` in Session 26: it makes Terraform wait for that auto-made rule so it can switch it off, and Azure didn't create it in time. Deleted the block, and App Insights created in under a minute. The daily cap call was fine (200 OK)
- **Azure created the Failure Anomalies rule later anyway.** Terraform doesn't track it, so it's now a step in end-of-day destroy
- **Wrong partition key on rebuild.** I recreated the chunks container with `/id` (the Session 16 command) instead of `/source` (Session 17). Search still worked, but the function's per-document lookup found nothing and logged `no-chunks`. Recreated it with `/source` and reloaded
- **Function stopped firing after the container was recreated.** Its change-feed bookmarks in `ragfeed/leases` still pointed at the deleted container. Fixed with `terraform apply -replace` on the leases container, a function restart, and another `ingest.py`
- **Known gap:** the function shows on the Application Map with no dependency lines. It sends its logs and requests but not its outbound calls

### What I learned
- When an apply hangs, `TF_LOG=DEBUG` plus reading the last lines of the log shows the exact API call it's stuck on, instead of guessing
- A provider feature flag can make Terraform wait on something Azure no longer does reliably
- Partition keys can't be changed after creation, and a query that passes the wrong partition key silently returns nothing
- Recreating a container that a change-feed trigger watches means resetting its leases too
- Cost per question is visible straight from traces: tokens times price

### Azure cost check
- Rebuild, two image builds and about 40 summaries: a few cents (list-price estimate)

## Next session's goal
- Session 27: Postgres with pgvector, compared against Cosmos DB
