data "azurerm_client_config" "current" {}

resource "random_string" "suffix" {
  length  = 5
  upper   = false
  special = false
}

resource "azurerm_resource_group" "lab" {
  name     = "rg-ai200-lab-eus"
  location = var.location
  tags     = { project = "ai200-lab" }
}