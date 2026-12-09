# Session 03: Azure Managed Redis for caching AND vector search.
# Smallest size (Balanced B0) with high availability OFF: dev/test only, no SLA, about half the price.
# RediSearch (vector search) rules, all fixed at create time:
#   - the module must be picked now (Redis 7.4 can't add modules later)
#   - clustering policy must be EnterpriseCluster or NoCluster, not OSSCluster (the default)
#   - eviction policy must be NoEviction
# Access keys stay off (the default). You sign in with Entra, added below as a Redis user.

resource "azurerm_managed_redis" "lab" {
  count                     = var.enable_redis ? 1 : 0
  name                      = "redis-ai200-eus-${random_string.suffix.result}"
  resource_group_name       = azurerm_resource_group.lab.name
  location                  = azurerm_resource_group.lab.location
  sku_name                  = "Balanced_B0"
  high_availability_enabled = false

  default_database {
    clustering_policy = "EnterpriseCluster"
    eviction_policy   = "NoEviction"
    client_protocol   = "Encrypted" # TLS only

    module {
      name = "RediSearch"
    }
  }
}

# Data access policy assignment: makes your Entra account a user of the default database.
resource "azurerm_managed_redis_access_policy_assignment" "me" {
  count            = var.enable_redis ? 1 : 0
  managed_redis_id = azurerm_managed_redis.lab[0].id
  object_id        = data.azurerm_client_config.current.object_id
}

output "redis_host" {
  value = one(azurerm_managed_redis.lab[*].hostname)
}