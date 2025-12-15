# Storage Module - Azure Storage Account with optimizations
# Demonstrates: Storage configuration, lifecycle management, security

terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.80"
    }
  }
}

# Storage Account
resource "azurerm_storage_account" "main" {
  name                          = var.storage_account_name
  resource_group_name           = var.resource_group_name
  location                      = var.location
  account_tier                  = var.account_tier
  account_replication_type      = var.replication_type
  account_kind                  = "StorageV2"
  access_tier                   = var.access_tier
  enable_https_traffic_only     = true
  min_tls_version               = "TLS1_2"
  allow_nested_items_to_be_public = false
  shared_access_key_enabled     = var.enable_shared_key_access
  public_network_access_enabled = var.enable_public_access

  # Blob properties
  blob_properties {
    versioning_enabled = var.enable_versioning

    change_feed_enabled           = var.enable_change_feed
    change_feed_retention_in_days = var.enable_change_feed ? var.change_feed_retention_days : null

    dynamic "delete_retention_policy" {
      for_each = var.enable_soft_delete ? [1] : []
      content {
        days = var.soft_delete_retention_days
      }
    }

    dynamic "container_delete_retention_policy" {
      for_each = var.enable_soft_delete ? [1] : []
      content {
        days = var.soft_delete_retention_days
      }
    }

    cors_rule {
      allowed_headers    = ["*"]
      allowed_methods    = ["GET", "HEAD", "OPTIONS"]
      allowed_origins    = var.cors_allowed_origins
      exposed_headers    = ["*"]
      max_age_in_seconds = 3600
    }
  }

  # Network rules
  network_rules {
    default_action             = var.enable_public_access ? "Allow" : "Deny"
    virtual_network_subnet_ids = var.allowed_subnet_ids
    ip_rules                   = var.allowed_ip_ranges
    bypass                     = ["AzureServices", "Metrics", "Logging"]
  }

  # Identity for RBAC
  identity {
    type = "SystemAssigned"
  }

  tags = var.tags
}

# Containers
resource "azurerm_storage_container" "containers" {
  for_each = var.containers

  name                  = each.key
  storage_account_name  = azurerm_storage_account.main.name
  container_access_type = each.value.access_type
}

# Lifecycle Management Policy
resource "azurerm_storage_management_policy" "lifecycle" {
  count = var.enable_lifecycle_management ? 1 : 0

  storage_account_id = azurerm_storage_account.main.id

  # Rule: Move to cool storage after 30 days
  rule {
    name    = "move-to-cool"
    enabled = true

    filters {
      prefix_match = ["logs/", "archives/"]
      blob_types   = ["blockBlob"]
    }

    actions {
      base_blob {
        tier_to_cool_after_days_since_modification_greater_than = 30
      }
      snapshot {
        tier_to_cool_after_days_since_creation_greater_than = 30
      }
    }
  }

  # Rule: Move to archive after 90 days
  rule {
    name    = "move-to-archive"
    enabled = true

    filters {
      prefix_match = ["logs/", "archives/"]
      blob_types   = ["blockBlob"]
    }

    actions {
      base_blob {
        tier_to_archive_after_days_since_modification_greater_than = 90
      }
    }
  }

  # Rule: Delete old data after 365 days
  rule {
    name    = "delete-old-data"
    enabled = true

    filters {
      prefix_match = ["logs/", "temp/"]
      blob_types   = ["blockBlob"]
    }

    actions {
      base_blob {
        delete_after_days_since_modification_greater_than = 365
      }
      snapshot {
        delete_after_days_since_creation_greater_than = 365
      }
      version {
        delete_after_days_since_creation = 90
      }
    }
  }
}

# Private Endpoint for secure access
resource "azurerm_private_endpoint" "blob" {
  count = var.enable_private_endpoint ? 1 : 0

  name                = "${var.storage_account_name}-blob-pe"
  location            = var.location
  resource_group_name = var.resource_group_name
  subnet_id           = var.private_endpoint_subnet_id

  private_service_connection {
    name                           = "${var.storage_account_name}-blob-psc"
    private_connection_resource_id = azurerm_storage_account.main.id
    is_manual_connection           = false
    subresource_names              = ["blob"]
  }

  tags = var.tags
}

# Private DNS Zone for private endpoint
resource "azurerm_private_dns_zone" "blob" {
  count = var.enable_private_endpoint && var.create_private_dns_zone ? 1 : 0

  name                = "privatelink.blob.core.windows.net"
  resource_group_name = var.resource_group_name

  tags = var.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "blob" {
  count = var.enable_private_endpoint && var.create_private_dns_zone ? 1 : 0

  name                  = "${var.storage_account_name}-dns-link"
  resource_group_name   = var.resource_group_name
  private_dns_zone_name = azurerm_private_dns_zone.blob[0].name
  virtual_network_id    = var.virtual_network_id

  tags = var.tags
}

resource "azurerm_private_dns_a_record" "blob" {
  count = var.enable_private_endpoint && var.create_private_dns_zone ? 1 : 0

  name                = var.storage_account_name
  zone_name           = azurerm_private_dns_zone.blob[0].name
  resource_group_name = var.resource_group_name
  ttl                 = 300
  records             = [azurerm_private_endpoint.blob[0].private_service_connection[0].private_ip_address]

  tags = var.tags
}

# Diagnostic settings
resource "azurerm_monitor_diagnostic_setting" "storage" {
  count = var.enable_diagnostics && var.log_analytics_workspace_id != null ? 1 : 0

  name                       = "${var.storage_account_name}-diagnostics"
  target_resource_id         = "${azurerm_storage_account.main.id}/blobServices/default"
  log_analytics_workspace_id = var.log_analytics_workspace_id

  enabled_log {
    category = "StorageRead"
  }

  enabled_log {
    category = "StorageWrite"
  }

  enabled_log {
    category = "StorageDelete"
  }

  metric {
    category = "Transaction"
    enabled  = true
  }

  metric {
    category = "Capacity"
    enabled  = true
  }
}
