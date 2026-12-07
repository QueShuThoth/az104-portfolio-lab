# Session 30 — Cosmos DB behind a private endpoint

**Date:** Dec 7
**Where:** lab root (Spoke 1 subnet), then `rag-app`, East US

## What I did
- Lab root: added `snet-func` (10.1.4.0/27) to Spoke 1 in `private-network.tf`, delegated to `Microsoft.App/environments`. The function can't share `snet-aca`, because one delegated subnet holds one Container Apps environment or one Flex Consumption app, not both
- rag-app: new `private-endpoints.tf` with a private endpoint `pe-cosmos-rag-eus` in `snet-pe` and a DNS zone group pointing at `privatelink.documents.azure.com` (built in Session 28). New output `cosmos_private_ip`
- `cosmos.tf`: `public_network_access_enabled = false` when private endpoints are on
- `functions.tf`: the function gets VNet integration through `snet-func`
- Plan: 1 to add, 2 to change, 0 to destroy. Nothing replaced
- Apply: `1 added, 2 changed, 0 destroyed`, `cosmos_private_ip = "10.1.3.4"`

## Verify
- **My laptop is locked out:** `search.py` failed with `(Forbidden) Request originated from IP ... through public internet. This is blocked by your Cosmos DB account firewall settings.` That's the goal
- **The app still works from inside Spoke 1:** the same question through the API's `/ask` came back with an answer citing session-12.md. The API's DNS lookup gets 10.1.3.4 from the zone linked to Spoke 1, so it goes through the private endpoint
- **The worker and the function still work:** uploaded `session-30-private-link.md`. App Insights showed the function's change feed fire on 6 new chunks and log `"event": "summarize", "source": "session-30-private-link.md", "status": "written", "chunks": 6`. The function only fires on new chunks in Cosmos, so the worker wrote them through the endpoint too

## What broke
- **`terraform validate` failed with "Reference to undeclared resource"** for `spoke1`, `hub` and `spoke1_func`. I'd pasted the lab root's `private-network.tf` into `rag-app/private-endpoints.tf`. Those resources only exist in the lab root's state; rag-app reaches them through `data` sources. Replaced the file with the right one and validate passed
- **A stray "terr" ended up on the last line of the upload note.** I typed into the editor instead of the terminal. Deleted it and saved before uploading
- **The steps file's function check and worker-log command needed fixing before Part 5.** The function check used `ends_with(...)` inside `--query`, and Windows `az` breaks on parentheses there, so it now pulls the subnet ID and checks the end in PowerShell. Worker logs come from Log Analytics, because the worker scales to zero and `az containerapp logs show` can't find a replica (same as Session 29)

## What I learned
- A private endpoint is a network card in my subnet with a private IP for one service. The DNS zone group writes the A records (the account name and its regional name) so the name resolves to that IP inside linked VNets
- Split-horizon DNS: the same name gives a private answer inside Spoke 1 and a public one on my laptop. Turning public access off is what turns that public answer into a 403
- Private endpoints cover traffic coming in to a service. VNet integration covers traffic going out from an app. The function needed the second to reach Cosmos through the first
- Locking down a database breaks every client outside the VNet, including my own laptop scripts. In production you'd add the endpoint first, check the apps, then close public access
- Locking down Cosmos changed nothing in the app's code or identity, only the network path

## Azure cost check
- rag-app resource group: 21 rows (19 plus `pe-cosmos-rag-eus` and `nic-pe-cosmos-rag-eus`)
- The private endpoint is about 1 cent an hour plus about 1 cent per GB through it. VNet integration for the function is free. Idle is now about 7 cents an hour with the registry, Service Bus and the Container Apps network pieces. List-price estimates

## Next session's goal
- Session 31: private endpoints for Foundry and Key Vault
