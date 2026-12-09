# Session 02: Postgres flexible server for pgvector TUNING (rag-app Session 27 did the basics).
# Same safe pattern as Session 27: Entra sign-in only, firewall open to your laptop's IP only.
# Two values come from environment variables, never from a file (public repo):
#   TF_VAR_pg_admin_upn  your Entra sign-in name
#   TF_VAR_my_ip         your laptop's public IP address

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

resource "azurerm_postgresql_flexible_server" "lab" {
  count               = var.enable_postgres ? 1 : 0
  name                = "psql-ai200-eus-${random_string.suffix.result}"
  resource_group_name = azurerm_resource_group.lab.name
  location            = var.pg_location
  version             = "17"
  sku_name            = "B_Standard_B1ms" # Burstable, 1 vCore, 2 GiB. NOT for real vector loads (see Part 6)
  storage_mb          = 32768
  storage_tier        = "P4"
  auto_grow_enabled   = false

  backup_retention_days        = 7
  geo_redundant_backup_enabled = false

  public_network_access_enabled = true # the firewall rule below limits it to your IP

  authentication {
    active_directory_auth_enabled = true
    password_auth_enabled         = false
    tenant_id                     = data.azurerm_client_config.current.tenant_id
  }

  lifecycle {
    ignore_changes = [zone]
  }
}

resource "azurerm_postgresql_flexible_server_active_directory_administrator" "me" {
  count               = var.enable_postgres ? 1 : 0
  server_name         = azurerm_postgresql_flexible_server.lab[0].name
  resource_group_name = azurerm_resource_group.lab.name
  tenant_id           = data.azurerm_client_config.current.tenant_id
  object_id           = data.azurerm_client_config.current.object_id
  principal_name      = var.pg_admin_upn
  principal_type      = "User"
}

# Allow-list pgvector ("vector") and Microsoft's DiskANN index ("pg_diskann").
# depends_on runs server changes one at a time; the server rejects overlapping changes.
resource "azurerm_postgresql_flexible_server_configuration" "extensions" {
  count      = var.enable_postgres ? 1 : 0
  name       = "azure.extensions"
  server_id  = azurerm_postgresql_flexible_server.lab[0].id
  value      = "VECTOR,PG_DISKANN"
  depends_on = [azurerm_postgresql_flexible_server_active_directory_administrator.me]
}

resource "azurerm_postgresql_flexible_server_firewall_rule" "my_laptop" {
  count            = var.enable_postgres ? 1 : 0
  name             = "my-laptop"
  server_id        = azurerm_postgresql_flexible_server.lab[0].id
  start_ip_address = var.my_ip
  end_ip_address   = var.my_ip
  depends_on       = [azurerm_postgresql_flexible_server_configuration.extensions]
}

resource "azurerm_postgresql_flexible_server_database" "vectorlab" {
  count      = var.enable_postgres ? 1 : 0
  name       = "vectorlab"
  server_id  = azurerm_postgresql_flexible_server.lab[0].id
  charset    = "UTF8"
  collation  = "en_US.utf8"
  depends_on = [azurerm_postgresql_flexible_server_firewall_rule.my_laptop]
}

output "pg_fqdn" {
  value = var.enable_postgres ? azurerm_postgresql_flexible_server.lab[0].fqdn : ""
}