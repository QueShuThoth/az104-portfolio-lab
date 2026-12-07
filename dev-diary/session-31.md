# Session 31 — Foundry and Key Vault behind private endpoints

**Date:** Dec 7
**Where:** `rag-app`, East US (the lab root didn't change)

## What I did
- `main.tf`: Foundry gets `public_network_access_enabled = false` when private endpoints are on
- `config.tf`: the same for Key Vault. App Configuration stays public on purpose: its Free tier allows no private endpoints (Developer allows 1, Standard 10, both billed daily). It only holds settings and a pointer to the Key Vault secret
- `private-endpoints.tf`: two new endpoints in `snet-pe`, `pe-foundry-rag-eus` (zone group with 3 zones: openai, cognitiveservices, services.ai) and `pe-kv-rag-eus` (vaultcore)
- Before: my laptop listed the Key Vault secret (`admin-key`) over the public internet, for the last time
- Plan: 2 to add, 2 to change, 0 to destroy. Apply: new outputs `foundry_private_ip = 10.1.3.7`, `keyvault_private_ip = 10.1.3.6`

## Verify
- Three private endpoints (Cosmos DB, Foundry, Key Vault), all `Approved`. Foundry and Key Vault public access `Disabled`
- DNS: Foundry's three zones each have an A record (10.1.3.8, 10.1.3.7, 10.1.3.9) and Key Vault's zone has 10.1.3.6
- My laptop is locked out of all three: Key Vault answers `Public network access is disabled and request is not from a trusted service nor via an approved private link`, Foundry's embeddings endpoint returns `403 Public access is disabled. Please configure private endpoint.`, and Cosmos DB still returns Forbidden
- The API restarted and `/config` showed `admin_key_loaded : True`: App Configuration (public) handed it a pointer, and it fetched the secret from Key Vault through the private endpoint
- Uploaded `session-31-private-ai.md`. The worker logged `"status": "ok", "chunks": 6` in Log Analytics, so its embeddings came from Foundry through the private endpoint

## What broke
- **Ran the "before" check and `terraform validate` in the lab root.** The output lookup failed (`Output "key_vault_name" not found`) and validate checked the wrong project. `cd rag-app` and ran them again
- **I expected one IP for Foundry's three zones; it got three.** A Foundry private endpoint is one network card with a separate private IP for each name it answers on (10.1.3.7, .8 and .9). Still one endpoint. The steps file was wrong and is fixed
- **Foundry took about 15 minutes to actually close.** Part 1 showed `Disabled` right away, but `search.py` from my laptop still got its embedding from Foundry and only failed at Cosmos DB. My `Select-String "403"` filter printed nothing, because the Cosmos error says `Forbidden`, not 403. A direct call to the embeddings endpoint at about 15 minutes finally returned the 403
- **The Log Analytics query ran into the next command.** Two lines pasted together (`-o tablepython search.py ...`), so the query didn't run. Ran it again on its own line
- **The steps file needed two fixes before Part 4 and 5:** the API restart assumed the revision name `ca-rag-api--v4`, so it now reads the latest revision name, and the worker logs come from Log Analytics because the worker scales to zero

## What I learned
- One Foundry resource answers on three names (`openai.azure.com`, `cognitiveservices.azure.com`, `services.ai.azure.com`), so one endpoint feeds three DNS zones, each with its own IP
- A setting that says `Disabled` in the portal isn't proof. Test from outside and wait out the delay before calling it done
- Terraform still works after public access closes, because it manages resources through Azure Resource Manager, not their data endpoints. But `az keyvault secret ...` from my laptop is refused
- Private Link has a tier line. App Configuration Free can't have an endpoint, so the design keeps the secret in Key Vault (private) and only a pointer in App Configuration (public)
- One `/ask` call now goes through all three endpoints: Foundry to embed, Cosmos DB to search, Foundry again to answer

## Azure cost check
- rag-app resource group: 25 rows (21 plus `pe-foundry-rag-eus`, `pe-kv-rag-eus` and their two network cards)
- Three private endpoints at about 1 cent an hour each, plus about 1 cent per GB through them. Idle is now about 9 cents an hour. List-price estimates

## Next session's goal
- Session 32: the README with architecture, costs and design decisions, a check that the public repo holds no IDs or state, then destroy both projects
