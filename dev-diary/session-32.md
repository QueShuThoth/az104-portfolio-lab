# Session 32 — Wrap-up: README, repo safety check, one destroy for both projects

**Date:** Dec 7
**Where:** both projects: `rag-app` first, then the lab root

## What I did
- `rag-app/README.md` (new): architecture diagram, what's in it session by session, the on/off switches, security decisions, what's still public and why, design decisions, cost summary
- `README.md` (top folder): now points to Part 2, shows Spoke 1's three new subnets and the five private DNS zones, and the free core count is 25
- `dev-diary/README.md` (new): an index of all 32 sessions
- One last question to the app: "Why does the function have its own subnet?" It answered that Flex Consumption needs a dedicated /27 delegated to `Microsoft.App/environments`, and that Azure won't share one subnet between a Container Apps environment and a Flex Consumption app, citing `session-30-private-link.md`. The app explaining its own network, through three private endpoints
- Destroyed `rag-app`, then the lab root

## Verify
- `git check-ignore`: both `today.auto.tfvars` files are covered by `*.tfvars` and both `terraform.tfstate` files by `*.tfstate`
- New untracked files: none are state, switch files, zips or Python caches
- Search of every tracked and new file for anything shaped like a subscription, tenant or object ID, or an email address: nothing (the one allowed GUID is Cosmos DB's built-in Data Contributor role, the same in every account)
- `rag-app` destroy: `Destroy complete!` (second run, see below)
- Lab root destroy: `Destroy complete! Resources: 40 destroyed.` (the 25-resource free core plus 5 DNS zones and 10 links)
- `az resource list`: only `NetworkWatcher_eastus`, `NetworkWatcher_westus` and `azure-free-service` (Azure's free-benefits record from signup). `az group list`: only `NetworkWatcherRG` and `azure-signup-rg`

## What broke
- **The Container Apps environment took over 25 minutes to delete.** Same as Session 29, only longer. I let it run instead of pressing Ctrl+C, so Terraform's state stayed clean
- **The resource group wouldn't delete.** Everything inside it was gone except the `Application Insights Smart Detection` action group, which Azure adds next to Application Insights and Terraform doesn't track. Terraform refuses to delete a group that still holds resources it doesn't know about. Deleted the action group with `az monitor action-group delete`, ran `terraform destroy` again, and the group went in 21 seconds
- **The error printed my full subscription ID.** Fine in my terminal, but that screenshot stays out of anything public

## What I learned
- Two Terraform states need an order: `rag-app` puts things in the lab's Spoke 1 subnets, so it has to go first, or Azure refuses to delete a subnet still in use
- Azure adds its own resources next to some services (the Smart Detection action group, the Failure Anomalies alert rule). Terraform can't delete what it never created, so the teardown needs a step for them
- A public repo needs a check before every push, not only a `.gitignore`. Searching for anything shaped like a GUID or an email catches IDs that slipped into a file, and the search prints only paths and line numbers so the check itself leaks nothing

## Azure cost check
- Nothing left billing: only the free Network Watchers and the free-benefits record
- Part 2 as a whole: one build day with everything up and one destroy at the end. Under $4 worst case, most of it the five DNS zones' monthly charge. List-price estimates; the real number shows in Cost Management in a day or two

## Next
- Part 2 is complete. Compare Cost Management with the README's cost table in a day or two
