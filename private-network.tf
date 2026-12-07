# Session 28: room in Spoke 1 for the RAG app, plus private DNS zones in the hub.
# Session 30: a third subnet, snet-func, for the function's VNet integration.
#
# Three subnets in vnet-spoke1-eus (free, always on):
#   snet-aca  10.1.2.0/27  Container Apps environment (Session 29). A workload profiles
#                          environment needs at least a /27, delegated to Microsoft.App/environments.
#   snet-pe   10.1.3.0/24  private endpoints for Cosmos DB, Foundry and Key Vault (Sessions 30-31)
#   snet-func 10.1.4.0/27  the Flex Consumption function's VNet integration (Session 30). Also
#                          delegated to Microsoft.App/environments, but Azure doesn't allow one
#                          subnet to be shared by a Container Apps environment and a Flex app.
#
# Five private DNS zones in rg-lab-hub-eus behind enable_private_dns, each linked to the hub
# and to Spoke 1. A private endpoint writes its private IP into the matching zone, and any
# VNet linked to that zone resolves the service's normal name to that private IP.
# Zone names are the ones Microsoft lists for each service; Azure only fills them in
# automatically if the names match exactly.

variable "enable_private_dns" {
  description = "Private DNS zones for the RAG app's private endpoints. Small monthly charge per zone."
  type        = bool
  default     = false
}

resource "azurerm_subnet" "spoke1_aca" {
  name                 = "snet-aca"
  resource_group_name  = azurerm_resource_group.spoke1.name
  virtual_network_name = azurerm_virtual_network.spoke1.name
  address_prefixes     = ["10.1.2.0/27"]

  delegation {
    name = "container-apps"
    service_delegation {
      name    = "Microsoft.App/environments"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

resource "azurerm_subnet" "spoke1_pe" {
  name                 = "snet-pe"
  resource_group_name  = azurerm_resource_group.spoke1.name
  virtual_network_name = azurerm_virtual_network.spoke1.name
  address_prefixes     = ["10.1.3.0/24"]
}

resource "azurerm_subnet" "spoke1_func" {
  name                 = "snet-func"
  resource_group_name  = azurerm_resource_group.spoke1.name
  virtual_network_name = azurerm_virtual_network.spoke1.name
  address_prefixes     = ["10.1.4.0/27"] # the smallest size Flex Consumption accepts for one app

  delegation {
    name = "flex-functions"
    service_delegation {
      name    = "Microsoft.App/environments"
      actions = ["Microsoft.Network/virtualNetworks/subnets/join/action"]
    }
  }
}

locals {
  all_private_dns_zones = {
    cosmos            = "privatelink.documents.azure.com"         # Cosmos DB for NoSQL
    openai            = "privatelink.openai.azure.com"            # Foundry: the endpoint the app calls
    cognitiveservices = "privatelink.cognitiveservices.azure.com" # Foundry: its cognitiveservices endpoint
    aiservices        = "privatelink.services.ai.azure.com"       # Foundry: the portal and Foundry SDKs
    keyvault          = "privatelink.vaultcore.azure.net"         # Key Vault
  }
  # Empty when the switch is off, so no zones and no links get built
  private_dns_zones = { for k, v in local.all_private_dns_zones : k => v if var.enable_private_dns }

  # Every zone gets a link to each of these VNets
  dns_link_vnets = {
    hub    = azurerm_virtual_network.hub.id
    spoke1 = azurerm_virtual_network.spoke1.id
  }

  dns_links = {
    for pair in setproduct(keys(local.private_dns_zones), keys(local.dns_link_vnets)) :
    "${pair[0]}-${pair[1]}" => { zone = pair[0], vnet = pair[1] }
  }
}

resource "azurerm_private_dns_zone" "rag" {
  for_each            = local.private_dns_zones
  name                = each.value
  resource_group_name = azurerm_resource_group.hub.name
}

resource "azurerm_private_dns_zone_virtual_network_link" "rag" {
  for_each              = local.dns_links
  name                  = "link-${each.value.vnet}"
  resource_group_name   = azurerm_resource_group.hub.name
  private_dns_zone_name = azurerm_private_dns_zone.rag[each.value.zone].name
  virtual_network_id    = local.dns_link_vnets[each.value.vnet]
  registration_enabled  = false # these zones only hold private endpoint records
}

output "spoke1_aca_subnet_id" {
  value = azurerm_subnet.spoke1_aca.id
}

output "spoke1_pe_subnet_id" {
  value = azurerm_subnet.spoke1_pe.id
}

output "private_dns_zones" {
  value = { for k, z in azurerm_private_dns_zone.rag : k => z.name }
}
