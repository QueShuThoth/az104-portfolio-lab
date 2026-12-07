# Session 30: Cosmos DB gets a private endpoint in Spoke 1, and its public endpoint is closed.
# Session 31 adds Foundry and Key Vault to this file.
#
# Everything here sits behind enable_private_endpoints (declared in Session 15's variables.tf).
# The subnet and the DNS zone belong to the lab root (Session 28), so this project only looks
# them up by name with data sources. Two projects, two state files, no copy-pasted IDs.
#
# What a private endpoint is: a network card (NIC) in snet-pe with a private IP from Spoke 1,
# wired to one service. The DNS zone group writes that IP into privatelink.documents.azure.com,
# so anything in a linked VNet (the hub and Spoke 1) resolves the account's normal name to it.
#
# Cost: a private endpoint is about 1 cent an hour, plus about 1 cent per GB that passes
# through it (list-price estimates). A lab's traffic is a few MB.

data "azurerm_subnet" "pe" {
  count                = var.enable_private_endpoints ? 1 : 0
  name                 = "snet-pe"
  virtual_network_name = "vnet-spoke1-eus"
  resource_group_name  = "rg-lab-spoke1-eus"
}

data "azurerm_private_dns_zone" "cosmos" {
  count               = var.enable_private_endpoints ? 1 : 0
  name                = "privatelink.documents.azure.com"
  resource_group_name = "rg-lab-hub-eus"
}

resource "azurerm_private_endpoint" "cosmos" {
  count                         = var.enable_private_endpoints ? 1 : 0
  name                          = "pe-cosmos-rag-eus"
  location                      = azurerm_resource_group.rag.location
  resource_group_name           = azurerm_resource_group.rag.name
  subnet_id                     = data.azurerm_subnet.pe[0].id
  custom_network_interface_name = "nic-pe-cosmos-rag-eus" # instead of a long generated name

  private_service_connection {
    name                           = "psc-cosmos-rag"
    private_connection_resource_id = azurerm_cosmosdb_account.rag.id
    subresource_names              = ["Sql"] # Cosmos DB for NoSQL
    is_manual_connection           = false   # same owner on both sides, so it's approved at once
  }

  # Writes the A records (the account and its East US regional name) into the hub's zone
  private_dns_zone_group {
    name                 = "default"
    private_dns_zone_ids = [data.azurerm_private_dns_zone.cosmos[0].id]
  }

  tags = { project = "rag-app" }
}

output "cosmos_private_ip" {
  value = try(azurerm_private_endpoint.cosmos[0].private_service_connection[0].private_ip_address, null)
}
