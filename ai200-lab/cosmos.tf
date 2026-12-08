# Session 01: Cosmos DB for NoSQL, serverless (pay per RU, no free-tier clash with rag-app).
variable "cosmos_consistency" {
  type    = string
  default = "Strong" # Part 4 changes this to "Session"
}

variable "cosmos_composite_index" {
  type    = bool
  default = false # Part 3 turns this on
}

resource "azurerm_cosmosdb_account" "lab" {
  count                         = var.enable_cosmos ? 1 : 0
  name                          = "cosmos-ai200-eus-${random_string.suffix.result}"
  location                      = azurerm_resource_group.lab.location
  resource_group_name           = azurerm_resource_group.lab.name
  offer_type                    = "Standard"
  kind                          = "GlobalDocumentDB"
  local_authentication_disabled = true # Entra only, no keys

  capabilities {
    name = "EnableServerless"
  }

  consistency_policy {
    consistency_level = var.cosmos_consistency
  }

  geo_location {
    location          = azurerm_resource_group.lab.location
    failover_priority = 0
  }
}

resource "azurerm_cosmosdb_sql_database" "helpdesk" {
  count               = var.enable_cosmos ? 1 : 0
  name                = "helpdesk"
  resource_group_name = azurerm_resource_group.lab.name
  account_name        = azurerm_cosmosdb_account.lab[0].name
}

# Tuned container: partition key /tenantId, the big /body object is NOT indexed.
resource "azurerm_cosmosdb_sql_container" "tickets" {
  count                 = var.enable_cosmos ? 1 : 0
  name                  = "tickets"
  resource_group_name   = azurerm_resource_group.lab.name
  account_name          = azurerm_cosmosdb_account.lab[0].name
  database_name         = azurerm_cosmosdb_sql_database.helpdesk[0].name
  partition_key_paths   = ["/tenantId"]
  partition_key_version = 2

  indexing_policy {
    indexing_mode = "consistent"

    included_path {
      path = "/*"
    }

    excluded_path {
      path = "/body/*"
    }

    excluded_path {
      path = "/\"_etag\"/?"
    }

    dynamic "composite_index" {
      for_each = var.cosmos_composite_index ? [1] : []
      content {
        index {
          path  = "/priority"
          order = "Descending"
        }
        index {
          path  = "/createdAt"
          order = "Descending"
        }
      }
    }
  }
}

# Same data, default policy (everything indexed), to compare write RUs.
resource "azurerm_cosmosdb_sql_container" "tickets_full" {
  count                 = var.enable_cosmos ? 1 : 0
  name                  = "tickets_full"
  resource_group_name   = azurerm_resource_group.lab.name
  account_name          = azurerm_cosmosdb_account.lab[0].name
  database_name         = azurerm_cosmosdb_sql_database.helpdesk[0].name
  partition_key_paths   = ["/tenantId"]
  partition_key_version = 2
}

# Holds our change feed bookmark (continuation token), like the lease container
# the .NET/Java change feed processor uses.
resource "azurerm_cosmosdb_sql_container" "leases" {
  count                 = var.enable_cosmos ? 1 : 0
  name                  = "leases"
  resource_group_name   = azurerm_resource_group.lab.name
  account_name          = azurerm_cosmosdb_account.lab[0].name
  database_name         = azurerm_cosmosdb_sql_database.helpdesk[0].name
  partition_key_paths   = ["/id"]
  partition_key_version = 2
}

# Me: Cosmos DB Built-in Data Contributor (data plane RBAC, separate from Azure RBAC).
resource "azurerm_cosmosdb_sql_role_assignment" "me" {
  count               = var.enable_cosmos ? 1 : 0
  resource_group_name = azurerm_resource_group.lab.name
  account_name        = azurerm_cosmosdb_account.lab[0].name
  role_definition_id  = "${azurerm_cosmosdb_account.lab[0].id}/sqlRoleDefinitions/00000000-0000-0000-0000-000000000002"
  principal_id        = data.azurerm_client_config.current.object_id
  scope               = azurerm_cosmosdb_account.lab[0].id
}

output "cosmos_endpoint" {
  value = one(azurerm_cosmosdb_account.lab[*].endpoint)
}