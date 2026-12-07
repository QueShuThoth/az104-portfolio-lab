# Dev Diary RAG chatbot: keyless, event-driven, private by default

A retrieval-augmented generation (RAG) chatbot that answers questions about this repo's own Dev Diary logs. Ask it "What broke when I added the VPN gateway?" and it searches the logs as vectors, sends the closest passages to a chat model, and answers with the file it used.

It's built entirely in Terraform across sessions 15 to 32, and it ends up running inside the hub-and-spoke network from [Part 1](../README.md), reaching Cosmos DB, the models and its secret only through private endpoints.

**Focus:** the same as Part 1. Cost optimization (FinOps) inside the Azure Well-Architected Framework first, then security and operational performance. No keys or passwords anywhere: every service signs in with Microsoft Entra ID and one user-assigned managed identity.

Logs for every session are in [`../dev-diary/`](../dev-diary/).

---

## Architecture

```mermaid
flowchart LR
  user(["You<br/>POST /ask"])

  subgraph S1["Spoke 1 (East US) vnet-spoke1-eus"]
    subgraph ACA["snet-aca 10.1.2.0/27<br/>Container Apps environment"]
      api["ca-rag-api<br/>FastAPI, scale to zero"]
      worker["ca-rag-worker<br/>no ingress, KEDA on queue length"]
    end
    subgraph FN["snet-func 10.1.4.0/27"]
      func["Flex Consumption function<br/>Cosmos DB change feed"]
    end
    subgraph PE["snet-pe 10.1.3.0/24<br/>private endpoints"]
      pec["pe-cosmos"]
      pef["pe-foundry"]
      pek["pe-kv"]
    end
  end

  subgraph HUB["Hub (East US)"]
    dns["5 private DNS zones<br/>linked to hub + Spoke 1"]
  end

  cosmos[("Cosmos DB for NoSQL<br/>free tier, vector index<br/>public access off")]
  foundry["Foundry<br/>gpt-5-mini + text-embedding-3-small<br/>public access off"]
  kv["Key Vault<br/>admin key<br/>public access off"]
  appcs["App Configuration (Free)<br/>settings + Key Vault reference"]
  blob["Blob Storage<br/>docs container"]
  eg["Event Grid<br/>BlobCreated, .md only"]
  sb["Service Bus queue<br/>ingest + dead-letter"]
  appi["Application Insights<br/>OpenTelemetry, local auth off"]

  user --> api
  api --> pef --> foundry
  api --> pec --> cosmos
  api --> appcs
  api --> pek --> kv
  blob --> eg --> sb --> worker
  worker --> pef
  worker --> pec
  cosmos -. "change feed" .-> func
  func --> pef
  api & worker & func -.-> appi
  dns -. "resolves to 10.1.3.x" .- PE
```

**A question (`/ask`):** embed the question with `text-embedding-3-small`, run a TOP-5 `VectorDistance` query in Cosmos DB (optionally filtered to one session), send those passages to `gpt-5-mini`, return the answer with its sources.

**A new document:** upload a `.md` to Blob Storage. Event Grid sends the `BlobCreated` event to a Service Bus queue. The worker wakes from zero, splits the file at its headings, embeds the pieces and writes them to Cosmos DB. The change feed then wakes the function, which writes a short summary of the document, and skips the model call when nothing really changed. A message that fails five times lands in the dead-letter queue.

---

## What's in it

| Layer | What | Session |
|---|---|---|
| Models | Foundry resource (`AIServices`, keys off), `gpt-5-mini` and `text-embedding-3-small` on Global Standard | 15 |
| Vector store | Cosmos DB for NoSQL, free tier, keys off, container with a vector policy and a `quantizedFlat` index | 16–17 |
| API | FastAPI `/ask` with sources and a session filter | 18 |
| Images | Container registry (Basic), admin user off, images built with `az acr build` (no Docker on the laptop) | 19 |
| Hosting | Container Apps (Consumption profile), scale to zero, pulls with its managed identity | 20 |
| Releases | Multiple-revision mode, revisions named after the image tag, 80/20 traffic split proven with KQL | 21 |
| Ingest | Service Bus Standard queue with dead-lettering, worker app with no ingress that scales 0 → 3 → 0 | 22 |
| Events | Blob Storage (Shared Key off) and an Event Grid system topic delivering with its own identity | 23 |
| Serverless | Flex Consumption function on the Cosmos DB change feed, writing per-document summaries | 24 |
| Config | App Configuration (Free) for settings, Key Vault (RBAC) for the one secret, rotation without a redeploy | 25 |
| Telemetry | Application Insights with local auth off, OpenTelemetry spans per step with token counts, Application Map | 26 |
| Comparison | Postgres flexible server with pgvector and HNSW, Entra-only sign-in, same question side by side, then turned off | 27 |
| Network | Spoke 1 subnets and five private DNS zones in the lab root | 28 |
| Network | Container Apps environment rebuilt inside `snet-aca` | 29 |
| Private Link | Cosmos DB private endpoint, public access off, function joins `snet-func` | 30 |
| Private Link | Foundry and Key Vault private endpoints, public access off | 31 |
| Wrap-up | This README, a repo safety check, one destroy for both projects | 32 |

---

## The on/off switches

Everything that bills by the hour sits behind a switch that defaults to off. On a build day the switches go in a gitignored `today.auto.tfvars`.

| Switch (rag-app) | What it turns on | Bills while idle? |
|---|---|---|
| none | Resource group, Log Analytics, Foundry and its two deployments, Cosmos DB (free tier), identity and roles, App Configuration (Free), Key Vault, Application Insights, Blob Storage, the function on Flex Consumption | No (pay per use only) |
| `enable_registry` | Container registry (Basic) and the API app | Yes, about 0.7 cents an hour |
| `enable_messaging` | Service Bus Standard, the worker, Event Grid wiring | Yes, about 1.4 cents an hour |
| `enable_postgres` | Postgres flexible server (B1ms) | Yes, about 2.2 cents an hour |
| `use_lab_network` | Container Apps environment inside `snet-aca` (needs the lab root up) | Yes, about 3.5 cents an hour for the load balancer and two public IPs Azure adds |
| `enable_private_endpoints` | Three private endpoints, public access off on Cosmos DB, Foundry and Key Vault, function VNet integration | Yes, about 1 cent an hour per endpoint |

| Switch (lab root) | What it turns on | Bills while idle? |
|---|---|---|
| `enable_private_dns` | Five private DNS zones, each linked to the hub and Spoke 1 | About $0.50 per zone per month |

All prices are list-price estimates for East US, not billing data.

---

## Security decisions

- **No keys or passwords, anywhere.** Local auth is off on Foundry, Cosmos DB, App Configuration and Application Insights. Shared Key is off on both storage accounts. The registry's admin user is off. Postgres has password sign-in off and takes Entra tokens only.
- **One user-assigned managed identity** for the API, the worker and the function, with only the roles it needs: Cognitive Services OpenAI User, Cosmos DB Built-in Data Contributor, AcrPull, Azure Service Bus Data Owner on the one ingest queue (KEDA needs it to read the queue length), Storage Blob Data Reader on the docs container, Storage Blob Data Owner on the function's own host storage, App Configuration Data Reader, Key Vault Secrets User and Monitoring Metrics Publisher.
- **The secret never touches Terraform state.** Terraform builds Key Vault and the permissions; the secret value is set with the Azure CLI.
- **Private endpoints for the data.** Cosmos DB, Foundry and Key Vault have public network access off. Inside the hub and Spoke 1 their normal names resolve to `10.1.3.x` through the private DNS zones; from anywhere else they refuse the connection.
- **No IDs in the repo.** The subscription ID comes from `ARM_SUBSCRIPTION_ID`, the tenant ID is read at plan time, personal values go in `TF_VAR_` variables marked sensitive, and `*.tfstate` and `*.tfvars` are gitignored.

## What's still public, and why

| Service | Why it isn't private |
|---|---|
| App Configuration | The Free tier allows no private endpoints (Developer allows 1, Standard 10, both billed daily). It holds settings and a Key Vault reference, never the secret. |
| Service Bus | Private endpoints need the Premium tier, far beyond a lab budget. Keys are off, so it only accepts Entra ID tokens. |
| Container registry | Private endpoints need the Premium tier. Admin user off, pulls by managed identity. |
| Blob Storage | Kept public so uploads work from the laptop. Shared Key off, Entra ID only. A storage private endpoint is the next step. |
| The API itself | It's the front door. An internal environment plus Application Gateway or Front Door is the production version. |

---

## Design decisions

| Decision | Chosen | Why | Trade-off |
|---|---|---|---|
| Vector store | Cosmos DB for NoSQL, free tier | $0 at this size, JSON documents fit the chunks, and the change feed drives the summaries | Postgres wins when the data is already relational or you want SQL joins next to the vector search (compared in Session 27) |
| Hosting | Container Apps, Consumption profile | Scales to zero, revisions and traffic splits built in, KEDA scaling on the queue | Cold start of 20 to 30 seconds on the first request |
| Function app resource | `azapi_resource` for Flex Consumption | azurerm's Flex resource (4.81) writes a key-based storage setting that breaks a storage account with Shared Key off | One resource outside azurerm's schema checks |
| Ingest | Event Grid → Service Bus queue → worker | Retries and a dead-letter queue for free, and the worker scales on queue length | Service Bus Standard bills about $10 a month left running |
| Two Terraform projects | Lab root and `rag-app`, separate state | Each can be built and destroyed on its own; `rag-app` finds the lab's subnets and zones with data sources | `rag-app` must be destroyed first, and the lab root must be up for Sessions 29 to 31 |
| Function networking | Its own subnet, `snet-func` | Flex Consumption needs a delegated /27, and Azure won't share one subnet with a Container Apps environment | One more subnet to plan for |
| Summaries | Skip the model call when the chunks haven't changed | Re-uploads cost nothing in tokens | A little code to compare before calling the model |

## Cost summary

| Sessions | What billed | Cost |
|---|---|---|
| 15–16 | Foundry and Cosmos DB, built and destroyed the same day | about $0 |
| 17–32 | One build day with everything up and one destroy at the end: registry, Service Bus, Postgres for one session, Container Apps network pieces, private endpoints, five DNS zones, model tokens | under $4 worst case, most of it the DNS zones' monthly charge (list-price estimate) |

Guardrails: monthly budgets of $20 and $10 on the subscription. Real numbers come from Cost Management a day or two after the build.

**FinOps choices that kept it cheap**
- Free tiers where they exist: Cosmos DB, App Configuration, Flex Consumption's monthly grant
- Scale to zero everywhere: both container apps and the function
- Billable pieces behind switches, Postgres turned off the moment its session ended
- `gpt-5-mini` with low reasoning effort, small 10K-tokens-a-minute deployments, and summaries that skip unchanged documents
- One destroy for both projects at the end of the day, then a resource list that shows only the free Network Watchers

## What I'd add next

- Storage private endpoint and an internal Container Apps environment behind Application Gateway
- Point-to-site VPN into the hub so the laptop can reach the private endpoints
- Remote state in a storage account
- An evaluation set of questions with expected sources, run on every new image tag

## Run it yourself

```powershell
az login
$env:ARM_SUBSCRIPTION_ID = (az account show --query id -o tsv)
cd rag-app
terraform init
terraform plan        # the free core
terraform apply
terraform destroy
```
Sessions 28 to 31 also need the lab root applied first (`terraform apply` in the top folder, with `enable_private_dns = true`), and destroyed after `rag-app`.
