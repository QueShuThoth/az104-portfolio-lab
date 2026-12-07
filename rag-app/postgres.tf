# Session 27: Azure Database for PostgreSQL flexible server with pgvector, to compare
# against Cosmos DB as a vector store. Behind enable_postgres because it bills by the hour.
#
# Keys off here too: password sign-in is disabled, so the only way in is a Microsoft Entra
# token. You are the Entra admin. The server is public but its firewall only lets in your
# laptop's IP address.
#
# Two values come from environment variables, never from a file (public repo):
#   TF_VAR_pg_admin_upn  your Entra sign-in name (Postgres matches it to your object ID)
#   TF_VAR_my_ip         your laptop's public IP address, for the firewall rule
# Both are marked sensitive, so plan and apply print "(sensitive value)" instead.

variable "pg_admin_upn" {
  description = "Your Entra user principal name. Set with $env:TF_VAR_pg_admin_upn"
  type        = string
  default     = ""
  sensitive   = true
}

variable "my_ip" {
  description = "Your laptop's public IP. Set with $env:TF_VAR_my_ip"
  type        = string
  default     = ""
  sensitive   = true
}

variable "pg_location" {
  description = "Region for the Postgres server. Change only if East US has no B1ms capacity"
  type        = string
  default     = "eastus"
}

resource "azurerm_postgresql_flexible_server" "rag" {
  count               = var.enable_postgres ? 1 : 0
  name                = "psql-rag-cus-${random_string.suffix.result}"
  resource_group_name = azurerm_resource_group.rag.name
  location            = var.pg_location
  version             = "17"
  sku_name            = "B_Standard_B1ms" # Burstable, 1 vCore, 2 GiB: the cheapest size
  storage_mb          = 32768             # 32 GiB, the minimum
  storage_tier        = "P4"
  auto_grow_enabled   = false

  backup_retention_days        = 7 # the minimum
  geo_redundant_backup_enabled = false

  public_network_access_enabled = true # the firewall rule below limits it to your IP

  authentication {
    active_directory_auth_enabled = true
    password_auth_enabled         = false # no admin password exists at all
    tenant_id                     = data.azurerm_client_config.current.tenant_id
  }

  tags = { project = "rag-app" }

  lifecycle {
    ignore_changes = [zone] # Azure picks a zone; don't fight it on every plan
  }
}

# You are the Entra admin (a member of azure_pg_admin, not a superuser)
resource "azurerm_postgresql_flexible_server_active_directory_administrator" "me" {
  count               = var.enable_postgres ? 1 : 0
  server_name         = azurerm_postgresql_flexible_server.rag[0].name
  resource_group_name = azurerm_resource_group.rag.name
  tenant_id           = data.azurerm_client_config.current.tenant_id
  object_id           = data.azurerm_client_config.current.object_id
  principal_name      = var.pg_admin_upn
  principal_type      = "User"
}

# Allow-list the pgvector extension. Its real name is "vector".
# The depends_on chain makes the server changes run one at a time, because the
# server rejects a second change while the first one is still running.
resource "azurerm_postgresql_flexible_server_configuration" "extensions" {
  count      = var.enable_postgres ? 1 : 0
  name       = "azure.extensions"
  server_id  = azurerm_postgresql_flexible_server.rag[0].id
  value      = "VECTOR"
  depends_on = [azurerm_postgresql_flexible_server_active_directory_administrator.me]
}

resource "azurerm_postgresql_flexible_server_firewall_rule" "my_laptop" {
  count            = var.enable_postgres ? 1 : 0
  name             = "my-laptop"
  server_id        = azurerm_postgresql_flexible_server.rag[0].id
  start_ip_address = var.my_ip
  end_ip_address   = var.my_ip
  depends_on       = [azurerm_postgresql_flexible_server_configuration.extensions]
}

output "pg_fqdn" {
  value = var.enable_postgres ? azurerm_postgresql_flexible_server.rag[0].fqdn : ""
}
