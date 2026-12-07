# Session 29 — Container Apps environment inside Spoke 1

**Date:** Dec 7
**Where:** `rag-app`, East US

## What I did
- Added a `use_lab_network` switch to `containerapps.tf`, a `data "azurerm_subnet"` lookup for `snet-aca` (built in Session 28 by the lab root), and `infrastructure_subnet_id` on the environment
- Plan: 3 to add, 1 to change, 3 to destroy. The environment, the API and the worker were replaced (`# forces replacement` on `infrastructure_subnet_id`). The 1 change is the usual `serverFarmId` casing drift on the function
- Apply: about 25 minutes, almost all of it deleting the old environment. Building the new one and both apps took a few minutes

## Verify
- Environment: `internal False`, a public ingress IP, `Succeeded`. `snet-aca` now shows `usedBy Microsoft.App/environments`
- Managed resource group `ME_cae-rag-app-eus...`: one load balancer (`capp-svc-lb`) and one public IP (`capp-svc-lb-ip`)
- API: new address (the default domain changed from `nicesky-...` to `bluegrass-...`). `/healthz` returned `ok`, and `/ask` answered about firewall route tables citing session-13.md. The managed identity, App Configuration and Key Vault came across with no changes
- Worker: uploaded session-26-tracing.md, and the queue drained (0 active, 0 dead-lettered). Log Analytics showed `"status": "ok", "source": "session-26-tracing.md", "chunks": 6`

## What broke
- **Ran `terraform validate` in the wrong folder.** The first validate ran in the lab root, not `rag-app`, so it checked the wrong project. `cd rag-app` first
- **The old environment took about 20 minutes to delete.** Terraform sat on "Still destroying..." past 12 minutes. I let it run instead of pressing Ctrl+C: the new environment has the same name, so the old one has to be fully gone first
- **The environment check printed an empty table.** `az containerapp env show` keeps its fields under `properties`, so the query needed `properties.vnetConfiguration.internal`, `properties.staticIp` and `properties.provisioningState`
- **`az containerapp logs show` said "Could not find a replica".** The worker had already finished and scaled to zero. Logs only stream from a running replica. The queue count, the revision list (`ScaledToZero`, `Healthy`) and a Log Analytics query on `ContainerAppConsoleLogs_CL` proved it worked
- **Fewer resources in the managed group than expected:** one public IP, not two. So the extra cost is about 3 cents an hour, not 3.5
- **`az monitor log-analytics query` needed an extension** that's only in preview. Answered `y` and it installed

## What I learned
- Putting a Container Apps environment in a VNet can't be done in place. It's a replace, and the default domain (and so the app URL) changes
- Anything tied to the identity (registry pull, App Configuration, Key Vault, Cosmos DB roles) survives an environment rebuild. The identity is the app's real "who am I", not the environment
- Azure builds a managed resource group (`ME_...`) with a load balancer and public IP for a VNet environment. That's where the extra cost lives, and you don't touch it
- A delegated subnet records which service owns it (`serviceAssociationLinks`), and nothing else can join it
- Scale-to-zero apps need logs from Log Analytics, not live log streaming
- `internal False` means the app is still public. Making it internal-only is a separate choice

## Azure cost check
- rag-app resource group: 19 rows, unchanged. The environment and apps were replaced, not added
- New: one Standard load balancer and one Standard public IP in the managed group, about 3 cents an hour. With the registry and Service Bus, idle is about 5.5 cents an hour. List-price estimates

## Next session's goal
- Session 30: give Cosmos DB a private endpoint in `snet-pe`, turn its public access off, move the function into Spoke 1 with a new `snet-func` subnet, and prove the app still works while my laptop is refused
