variable "location" {
  type    = string
  default = "eastus"
}

# One switch per session. All off by default; today.auto.tfvars turns on today's.
variable "enable_cosmos" {
  type    = bool
  default = false
}

variable "enable_postgres" {
  type    = bool
  default = false
}

variable "enable_redis" {
  type    = bool
  default = false
}

variable "enable_aks" {
  type    = bool
  default = false
}

variable "enable_appservice" {
  type    = bool
  default = false
}