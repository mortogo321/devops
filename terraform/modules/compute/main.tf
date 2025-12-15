# Compute Module - Azure Kubernetes Service
# Demonstrates: AKS cluster, node pools, autoscaling, workload identity

terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.80"
    }
  }
}

# User Assigned Identity for AKS
resource "azurerm_user_assigned_identity" "aks" {
  name                = "${var.cluster_name}-identity"
  location            = var.location
  resource_group_name = var.resource_group_name

  tags = var.tags
}

# Log Analytics Workspace for monitoring
resource "azurerm_log_analytics_workspace" "aks" {
  count = var.enable_monitoring ? 1 : 0

  name                = "${var.cluster_name}-logs"
  location            = var.location
  resource_group_name = var.resource_group_name
  sku                 = "PerGB2018"
  retention_in_days   = var.log_retention_days

  tags = var.tags
}

# Azure Kubernetes Service Cluster
resource "azurerm_kubernetes_cluster" "main" {
  name                = var.cluster_name
  location            = var.location
  resource_group_name = var.resource_group_name
  dns_prefix          = var.cluster_name
  kubernetes_version  = var.kubernetes_version
  sku_tier            = var.sku_tier

  # Default node pool (system)
  default_node_pool {
    name                        = "system"
    vm_size                     = var.system_node_pool.vm_size
    vnet_subnet_id              = var.subnet_id
    zones                       = var.availability_zones
    node_count                  = var.system_node_pool.node_count
    min_count                   = var.system_node_pool.enable_auto_scaling ? var.system_node_pool.min_count : null
    max_count                   = var.system_node_pool.enable_auto_scaling ? var.system_node_pool.max_count : null
    enable_auto_scaling         = var.system_node_pool.enable_auto_scaling
    max_pods                    = var.system_node_pool.max_pods
    os_disk_size_gb             = var.system_node_pool.os_disk_size_gb
    os_disk_type                = "Ephemeral"
    only_critical_addons_enabled = true
    temporary_name_for_rotation = "systemtemp"

    upgrade_settings {
      max_surge = "33%"
    }

    node_labels = {
      "nodepool-type" = "system"
      "environment"   = var.environment
    }
  }

  # Identity configuration
  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.aks.id]
  }

  # Network configuration
  network_profile {
    network_plugin      = var.network_plugin
    network_policy      = var.network_policy
    dns_service_ip      = var.dns_service_ip
    service_cidr        = var.service_cidr
    load_balancer_sku   = "standard"
    outbound_type       = var.outbound_type

    load_balancer_profile {
      managed_outbound_ip_count = var.outbound_ip_count
    }
  }

  # Azure AD integration
  dynamic "azure_active_directory_role_based_access_control" {
    for_each = var.enable_azure_ad_rbac ? [1] : []
    content {
      managed                = true
      azure_rbac_enabled     = true
      admin_group_object_ids = var.admin_group_ids
    }
  }

  # Container Insights
  dynamic "oms_agent" {
    for_each = var.enable_monitoring ? [1] : []
    content {
      log_analytics_workspace_id = azurerm_log_analytics_workspace.aks[0].id
    }
  }

  # Key Vault secrets provider
  key_vault_secrets_provider {
    secret_rotation_enabled  = true
    secret_rotation_interval = "2m"
  }

  # Workload Identity
  oidc_issuer_enabled       = true
  workload_identity_enabled = true

  # Auto-upgrade channel
  automatic_channel_upgrade = var.auto_upgrade_channel

  # Maintenance window
  maintenance_window {
    allowed {
      day   = "Sunday"
      hours = [0, 4]
    }
  }

  tags = var.tags

  lifecycle {
    ignore_changes = [
      default_node_pool[0].node_count
    ]
  }
}

# User node pool for workloads
resource "azurerm_kubernetes_cluster_node_pool" "user" {
  for_each = var.user_node_pools

  name                  = each.key
  kubernetes_cluster_id = azurerm_kubernetes_cluster.main.id
  vm_size               = each.value.vm_size
  vnet_subnet_id        = var.subnet_id
  zones                 = var.availability_zones
  node_count            = each.value.node_count
  min_count             = each.value.enable_auto_scaling ? each.value.min_count : null
  max_count             = each.value.enable_auto_scaling ? each.value.max_count : null
  enable_auto_scaling   = each.value.enable_auto_scaling
  max_pods              = each.value.max_pods
  os_disk_size_gb       = each.value.os_disk_size_gb
  os_disk_type          = "Ephemeral"
  mode                  = "User"
  priority              = each.value.priority
  eviction_policy       = each.value.priority == "Spot" ? "Delete" : null
  spot_max_price        = each.value.priority == "Spot" ? each.value.spot_max_price : null

  upgrade_settings {
    max_surge = "33%"
  }

  node_labels = merge(
    {
      "nodepool-type" = each.key
      "environment"   = var.environment
    },
    each.value.node_labels
  )

  node_taints = each.value.node_taints

  tags = var.tags

  lifecycle {
    ignore_changes = [
      node_count
    ]
  }
}

# Diagnostic settings
resource "azurerm_monitor_diagnostic_setting" "aks" {
  count = var.enable_monitoring ? 1 : 0

  name                       = "${var.cluster_name}-diagnostics"
  target_resource_id         = azurerm_kubernetes_cluster.main.id
  log_analytics_workspace_id = azurerm_log_analytics_workspace.aks[0].id

  enabled_log {
    category = "kube-apiserver"
  }

  enabled_log {
    category = "kube-controller-manager"
  }

  enabled_log {
    category = "kube-scheduler"
  }

  enabled_log {
    category = "kube-audit"
  }

  enabled_log {
    category = "cluster-autoscaler"
  }

  metric {
    category = "AllMetrics"
    enabled  = true
  }
}
