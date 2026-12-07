# Session 31: Foundry and Key Vault behind private endpoints

## What changed
Foundry (the models) and Key Vault (the admin key) each got a private endpoint in snet-pe in Spoke 1, and both had public network access turned off. With Cosmos DB from Session 30, every data call the app makes now stays inside the lab network.

## Three zones for one Foundry resource
A Foundry resource answers on three names: openai.azure.com, cognitiveservices.azure.com and services.ai.azure.com. Its one private endpoint (subresource "account") gets a DNS zone group with all three privatelink zones, so each name resolves to the same private IP inside the hub and Spoke 1.

## What stayed public and why
App Configuration stays public. The Free tier allows no private endpoints (Developer allows one, Standard ten). It holds settings and a Key Vault reference, never the secret. The app resolves that reference by calling Key Vault itself, through the private endpoint.

## What a refusal looks like
From the laptop, Key Vault answers "Public network access is disabled and request is not from a trusted service nor via an approved private link", and Foundry returns 403 "Public access is disabled". Terraform still works, because it manages these resources through Azure Resource Manager.

## Cost
Three private endpoints at about 1 cent an hour each, plus about 1 cent per GB through them, list price.
