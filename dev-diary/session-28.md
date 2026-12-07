# Session 28 — Spoke 1 subnets and private DNS zones

**Date:** Dec 7
**Where:** lab root (`C:\Dev\az104-portfolio-lab`), East US

## What I did
- Brought the hub-and-spoke network back up from the lab root, with the VPN gateway and firewall switches left off
- Added two subnets to Spoke 1 in `private-network.tf`:
  - `snet-aca` 10.1.2.0/27, delegated to `Microsoft.App/environments`, for the Container Apps environment in Session 29
  - `snet-pe` 10.1.3.0/24, for private endpoints in Sessions 30 and 31
- Added five private DNS zones in the hub resource group, each linked to the hub and to Spoke 1 (10 links), using `for_each` over `setproduct(zones, vnets)`:
  - `privatelink.documents.azure.com` (Cosmos DB)
  - `privatelink.cognitiveservices.azure.com` and `privatelink.openai.azure.com` (Foundry / Azure OpenAI)
  - `privatelink.services.ai.azure.com` (Foundry)
  - `privatelink.vaultcore.azure.net` (Key Vault)
- One switch in `today.auto.tfvars`: `enable_private_dns = true`
- Apply: 39 added, no errors

## Verify
- Subnets: 3 rows (snet-workload, snet-aca delegated to Container Apps, snet-pe)
- Zones: 5 rows, each with 1 record set (the SOA) and 2 virtual network links
- DNS from my laptop: the Cosmos DB name resolves through Microsoft's normal CNAME chain to a public IP (52.191.x.x)

## What broke
- **Nothing in the apply.** 39 added on the first try
- **My DNS check expected the wrong thing.** I expected `cosmos-rag-eus-<suffix>.documents.azure.com` to show a CNAME to `privatelink.documents.azure.com`. It didn't: it went straight to `cdb-ms-prod-eastus1-...` and a public IP. Azure only adds the `privatelink` CNAME once the account has a private endpoint, and Cosmos doesn't get one until Session 30. So this is the "before" picture, not a failure
- **The plan outputs print my subscription ID.** `spoke1_aca_subnet_id` and `spoke1_pe_subnet_id` are full resource IDs. Fine in my terminal since I'm not recording anymore, but they stay out of screenshots and anything public

## What I learned
- A Container Apps environment in your own VNet needs its own delegated subnet. A workload profiles environment needs at least a /27
- A private DNS zone does nothing alone. A VNet only uses it once a virtual network link exists, so each zone needs one link per VNet that should resolve privately (here, hub and Spoke 1)
- Zone names have to match Microsoft's list exactly, or a private endpoint can't register its record automatically
- The `privatelink` CNAME is added by Azure when a private endpoint is created. Before that, the public name resolves the normal way
- From outside the VNet (my laptop), the name will still resolve to a public IP even after Session 30. That's split-horizon DNS: only linked VNets see the private answer
- `setproduct` turns two lists into every pair, which is how 5 zones x 2 VNets becomes 10 links in one resource block

## Azure cost check
- Hub resource group: 16 rows (vnet-hub-eus, 5 zones, 10 links). No VPN gateway, no firewall
- rag-app resource group: 19 rows, unchanged from Session 27
- Private DNS zones list at $0.50 per zone per month, so up to $2.50 this month for five. Lookups are a fraction of a cent. The network itself is free. List-price estimates

## Next session's goal
- Session 29: rebuild the Container Apps environment inside `snet-aca` in Spoke 1, with the API and worker on it, and prove the app still answers and ingests (rag-app)
