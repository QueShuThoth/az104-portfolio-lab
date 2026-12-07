# Dev Diary

One log per session, written right after each recording. Part 1 is the hub-and-spoke network ([README](../README.md)); Part 2 is the RAG chatbot ([README](../rag-app/README.md)).

## Part 1: hub-and-spoke network

| Session | What |
|---|---|
| [01](session-01.md) | Set up the repo and plan before deploying anything |
| [02](session-02.md) | First clean `terraform plan`: hub resource group and VNet |
| [03](session-03.md) | First apply and destroy of the hub |
| [04](session-04.md) | GatewaySubnet and AzureFirewallSubnet in the hub |
| [05](session-05.md) | Spoke 1 in East US |
| [06](session-06.md) | Hub to Spoke 1 peering |
| [07](session-07.md) | Spoke 2 in West US |
| [08](session-08.md) | Global peering, hub to Spoke 2 |
| [09](session-09.md) | NSG on each spoke's workload subnet |
| [10](session-10.md) | Hub VPN gateway behind an on/off switch |
| [11](session-11.md) | Simulated on-prem network and a site-to-site VPN |
| [12](session-12.md) | Azure Firewall Basic behind its own switch |
| [13](session-13.md) | Route tables sending spoke traffic through the firewall |
| [14](session-14.md) | README for Part 1 |

## Part 2: RAG chatbot, private by default

| Session | What |
|---|---|
| [15](session-15.md) | Keyless Foundry resource with a chat and an embedding model |
| [16](session-16.md) | Keyless model calls, Cosmos DB free tier, first vector search |
| [17](session-17.md) | All Dev Diary logs loaded as vectors and searched |
| [18](session-18.md) | FastAPI `/ask` with sources and a session filter |
| [19](session-19.md) | Container registry (Basic) and a cloud-built `v1` image |
| [20](session-20.md) | Container Apps with a managed identity, scale to zero |
| [21](session-21.md) | Revisions, a 20% traffic split and KQL to prove it |
| [22](session-22.md) | Service Bus queue and a worker that scales 0 → 3 → 0, dead-letter queue |
| [23](session-23.md) | Blob upload → Event Grid → queue → worker → Cosmos DB |
| [24](session-24.md) | Flex Consumption function on the Cosmos DB change feed |
| [25](session-25.md) | App Configuration for settings, Key Vault for the secret |
| [26](session-26.md) | Application Insights with OpenTelemetry, keys off |
| [27](session-27.md) | Postgres with pgvector compared against Cosmos DB, then turned off |
| [28](session-28.md) | Hub and spokes back up, Spoke 1 subnets, five private DNS zones |
| [29](session-29.md) | Container Apps environment moved into Spoke 1 |
| [30](session-30.md) | Cosmos DB private endpoint, public access off |
| [31](session-31.md) | Foundry and Key Vault private endpoints, public access off |
| [32](session-32.md) | RAG README, repo safety check, one destroy for both projects |
