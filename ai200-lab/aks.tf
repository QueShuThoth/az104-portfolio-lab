# Session 04: the smallest useful AKS cluster. Free control plane, ONE small node.
# Costs while it exists: the node VM, its OS disk, and the Standard load balancer with
# its public IPs (AKS always creates one for outbound traffic). Destroy at the end.

variable "aks_vm_size" {
  description = "Node size. Standard_B2s is the cheapest that AKS allows for a system pool (2 vCPU, 4 GiB)"
  type        = string
  default     = "Standard_B2s"
}

resource "azurerm_kubernetes_cluster" "lab" {
  count               = var.enable_aks ? 1 : 0
  name                = "aks-ai200-eus"
  location            = azurerm_resource_group.lab.location
  resource_group_name = azurerm_resource_group.lab.name
  dns_prefix          = "aksai200${random_string.suffix.result}"
  sku_tier            = "Free" # no uptime SLA, no control plane charge

  default_node_pool {
    name                        = "system"
    vm_size                     = var.aks_vm_size
    node_count                  = 1
    os_disk_size_gb             = 30
    temporary_name_for_rotation = "tmpsystem"
  }

  identity {
    type = "SystemAssigned"
  }

  network_profile {
    network_plugin      = "azure"
    network_plugin_mode = "overlay" # pods get IPs from a private range, not from a VNet subnet
    load_balancer_sku   = "standard"
  }
}

output "aks_name" {
  value = one(azurerm_kubernetes_cluster.lab[*].name)
}