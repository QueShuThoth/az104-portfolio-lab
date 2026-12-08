# AI-200 Lab, Session 1: Cosmos DB costs in request units

**Date:** Dec 8
**Where:** `ai200-lab` (its own Terraform state, separate from the AZ Lab)

## What I did
- Built a serverless Cosmos DB account (keys off, Entra ID only) with a `helpdesk` database and three containers: `tickets` (partition key `/tenantId`, `/body/*` left out of the index), `tickets_full` (same, everything indexed, for comparison) and `leases` (holds the change feed bookmark)
- Gave myself the Built-in Data Contributor role on the data
- Seeded 60 help desk tickets across three tenants (contoso, fabrikam, northwind), like three client companies at an MSP
- Measured what reads, writes, an ORDER BY and consistency levels cost in RUs
- Built a change feed reader that saves its continuation token and picks up where it stopped
- Destroyed everything

## Verify
- Apply: `Apply complete! Resources: 8 added` (the account came up in under 2 minutes)
- **Part 1, seed:** 60 tickets, 525.6 RU total
- **Part 2, reads:** point read 2.10 RU (a bit over the 1 RU estimate because each ticket carries a body); query by id for the same item 5.90 RU, almost 3x
- **Part 2, writes:** 8.76 RU with `/body` out of the index vs 15.43 RU with everything indexed, about 43% cheaper
- **Part 3, ORDER BY on two fields:** failed without a composite index. Turned on `cosmos_composite_index`, apply `1 changed` in 16 seconds with no data lost, then **Worked, 6.18 RU**
- **Part 4, consistency:** with Strong as the default, default and Strong reads 2.10 RU vs Session and Eventual 1.05 RU, exactly 2x. After switching the default to Session, the default read dropped to 1.05 RU and a client asking for Strong came back **REJECTED**
- **Part 5, change feed:** first read had no bookmark and listed all 61 tickets. After updating 3 tickets (contoso-001 twice) and deleting northwind-020, the next read resumed from the token and showed only 3 changes. contoso-001 showed once, as `closed`, and the delete didn't show. A third read: 0 changes
- Destroy: `Destroy complete! Resources: 8 destroyed.` (the account took 8m5s, the resource group 1m4s)

## What broke
- **Pre-flight, empty files:** I created the 8 files but didn't paste their contents. Terraform treats empty files as valid, so `validate` passed and `plan` said `No changes`. The giveaway was that `init` installed no providers. Pasted the contents, saved each one, and the plan said `8 to add`
- **Pre-flight, typo:** `requirements.txt` was named `equirements.txt`, so pip couldn't find it. Renamed it
- **An unsaved file:** `cosmos_lab.py` still had VS Code's white dot on its tab. Ctrl+S before running anything
- **Part 4 apply said `2 changed`, not 1.** Only the account's consistency was meant to change. Everything still worked; the second change was most likely the provider rewriting a setting on a related resource when the account updated. Worth reading the plan detail next time before typing yes
- **Screenshots show my subscription ID** in the resource IDs. Fine in my terminal, kept out of anything public

## What I learned
- RUs are the bill. A point read (id plus partition key) is the cheapest call Cosmos has; a query for the same item goes through the query engine and costs about 3x
- Every indexed path costs RUs on every write. Leaving out paths you never filter or sort on (`/body/*`) cut write cost by about 43%
- A sort on two fields needs a composite index. Without it the query fails outright, it doesn't just run slowly
- Strong reads cost 2x Session or Eventual because they check two replicas. A client can relax consistency below the account default, never ask for stronger
- Latest version change feed mode gives the latest version of each changed item, not every step in between, and doesn't show deletes. To catch deletes: a soft-delete flag plus TTL, or all versions and deletes mode (needs continuous backup)
- In Python the change feed is a pull model and I keep the continuation token myself. .NET and Java have the change feed processor library; Azure Functions has the Cosmos DB trigger

## Azure cost check
- `az group list`: only `azure-signup-rg` and `NetworkWatcherRG`. Nothing left billing
- Serverless, up about 2 hours, a few hundred RUs of work: a cent or less. List-price estimate

## Next
- AI-200 Lab, Session 2: tuning pgvector in Postgres for speed and recall
