# Session 30: Cosmos DB behind a private endpoint

## What changed
Cosmos DB got a private endpoint, pe-cosmos-rag-eus, in snet-pe (10.1.3.0/24) in Spoke 1. Its public network access is now off. The function app joined a new subnet, snet-func (10.1.4.0/27), so the Cosmos DB change feed can still reach it.

## How the DNS works
The private endpoint's DNS zone group writes two A records into privatelink.documents.azure.com in the hub: the account name and its East US regional name. The zone is linked to the hub and Spoke 1. Inside those VNets the account name resolves to a 10.1.3.x address. Outside them, public DNS still returns the public address, so the same name works in both places.

## What a refusal looks like
With public access off, a laptop call gets 403 Forbidden with "Request originated from client IP through public internet. This is blocked by your Cosmos DB account firewall settings." Management calls with az cosmosdb still work, because they go through Azure Resource Manager.

## Why the function needed its own subnet
Flex Consumption VNet integration needs a subnet of at least /27 delegated to Microsoft.App/environments. Azure doesn't allow one subnet to be shared by a Container Apps environment and a Flex Consumption app, so snet-aca couldn't be reused.

## Cost
A private endpoint is about 1 cent an hour plus about 1 cent per GB through it, list price. VNet integration for the function is free.