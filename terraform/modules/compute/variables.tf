# Compute Module Variables

variable "cluster_name" {
  description = "Name of the AKS cluster"
  type        = string
}

variable "environment" {
  description = "Environment name"
  type        = string
}

variable "location" {
  description = "Azure region"
  type        = string
}

variable "resource_group_name" {
  description = "Name of the resource group"
  type        = string
}

variable "subnet_id" {
  description = "Subnet ID for the AKS nodes"
  type        = string
}

variable "kubernetes_version" {
  description = "Kubernetes version"
  type        = string
  default     = "1.28"
}

variable "sku_tier" {
  description = "AKS SKU tier (Free or Standard)"
  type        = string
  default     = "Standard"
  validation {
    condition     = contains(["Free", "Standard"], var.sku_tier)
    error_message = "SKU tier must be Free or Standard."
  }
}

variable "system_node_pool" {
  description = "Configuration for system node pool"
  type = object({
    vm_size             = string
    node_count          = number
    min_count           = number
    max_count           = number
    enable_auto_scaling = bool
    max_pods            = number
    os_disk_size_gb     = number
  })
  default = {
    vm_size             = "Standard_D4s_v3"
    node_count          = 3
    min_count           = 2
    max_count           = 5
    enable_auto_scaling = true
    max_pods            = 50
    os_disk_size_gb     = 100
  }
}

variable "user_node_pools" {
  description = "Map of user node pool configurations"
  type = map(object({
    vm_size             = string
    node_count          = number
    min_count           = number
    max_count           = number
    enable_auto_scaling = bool
    max_pods            = number
    os_disk_size_gb     = number
    priority            = string
    spot_max_price      = optional(number)
    node_labels         = map(string)
    node_taints         = list(string)
  }))
  default = {
    workload = {
      vm_size             = "Standard_D8s_v3"
      node_count          = 3
      min_count           = 2
      max_count           = 10
      enable_auto_scaling = true
      max_pods            = 50
      os_disk_size_gb     = 100
      priority            = "Regular"
      node_labels         = {}
      node_taints         = []
    }
  }
}

variable "availability_zones" {
  description = "List of availability zones"
  type        = list(string)
  default     = ["1", "2", "3"]
}

variable "network_plugin" {
  description = "Network plugin (azure or kubenet)"
  type        = string
  default     = "azure"
}

variable "network_policy" {
  description = "Network policy (azure or calico)"
  type        = string
  default     = "azure"
}

variable "dns_service_ip" {
  description = "DNS service IP"
  type        = string
  default     = "10.2.0.10"
}

variable "service_cidr" {
  description = "Service CIDR"
  type        = string
  default     = "10.2.0.0/16"
}

variable "outbound_type" {
  description = "Outbound type (loadBalancer or userDefinedRouting)"
  type        = string
  default     = "loadBalancer"
}

variable "outbound_ip_count" {
  description = "Number of outbound IPs"
  type        = number
  default     = 2
}

variable "enable_azure_ad_rbac" {
  description = "Enable Azure AD RBAC integration"
  type        = bool
  default     = true
}

variable "admin_group_ids" {
  description = "List of Azure AD group IDs for cluster admins"
  type        = list(string)
  default     = []
}

variable "enable_monitoring" {
  description = "Enable Container Insights monitoring"
  type        = bool
  default     = true
}

variable "log_retention_days" {
  description = "Log retention in days"
  type        = number
  default     = 30
}

variable "auto_upgrade_channel" {
  description = "Auto-upgrade channel (none, patch, stable, rapid, node-image)"
  type        = string
  default     = "patch"
}

variable "tags" {
  description = "Tags to apply to resources"
  type        = map(string)
  default     = {}
}
