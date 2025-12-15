# Production Environment Configuration
# Demonstrates: Production-grade infrastructure with high availability

terraform {
  required_version = ">= 1.6.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.80"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  backend "azurerm" {
    resource_group_name  = "tfstate-rg"
    storage_account_name = "tfstatedevops"
    container_name       = "tfstate"
    key                  = "prod/terraform.tfstate"
  }
}

provider "azurerm" {
  features {
    key_vault {
      purge_soft_delete_on_destroy = false
      recover_soft_deleted_key_vaults = true
    }
    resource_group {
      prevent_deletion_if_contains_resources = true
    }
  }
}

locals {
  environment  = "prod"
  project_name = "devops-demo"
  location     = "eastus2"

  common_tags = {
    Environment = local.environment
    Project     = local.project_name
    ManagedBy   = "Terraform"
    CostCenter  = "Production"
    Compliance  = "SOC2"
  }
}

resource "azurerm_resource_group" "main" {
  name     = "${local.project_name}-${local.environment}-rg"
  location = local.location
  tags     = local.common_tags
}

resource "random_string" "suffix" {
  length  = 6
  special = false
  upper   = false
}

# Networking Module - Production configuration
module "networking" {
  source = "../../modules/networking"

  project_name        = local.project_name
  environment         = local.environment
  location            = local.location
  resource_group_name = azurerm_resource_group.main.name

  vnet_address_space = ["10.100.0.0/16"]

  subnets = {
    aks = {
      address_prefix    = "10.100.0.0/20" # Large subnet for production
      service_endpoints = ["Microsoft.Sql", "Microsoft.Storage", "Microsoft.KeyVault", "Microsoft.ContainerRegistry"]
    }
    appgateway = {
      address_prefix    = "10.100.16.0/24"
      service_endpoints = []
    }
    privateendpoints = {
      address_prefix    = "10.100.17.0/24"
      service_endpoints = []
    }
    bastion = {
      address_prefix    = "10.100.18.0/27"
      service_endpoints = []
    }
  }

  enable_nat_gateway = true
  enable_private_dns = true
  availability_zones = ["1", "2", "3"]

  tags = local.common_tags
}

# Compute Module (AKS) - Production configuration
module "compute" {
  source = "../../modules/compute"

  cluster_name        = "${local.project_name}-${local.environment}-aks"
  environment         = local.environment
  location            = local.location
  resource_group_name = azurerm_resource_group.main.name
  subnet_id           = module.networking.subnet_ids["aks"]

  kubernetes_version = "1.28"
  sku_tier           = "Standard" # Standard tier for SLA

  system_node_pool = {
    vm_size             = "Standard_D4s_v3"
    node_count          = 3
    min_count           = 3
    max_count           = 5
    enable_auto_scaling = true
    max_pods            = 50
    os_disk_size_gb     = 100
  }

  user_node_pools = {
    general = {
      vm_size             = "Standard_D8s_v3"
      node_count          = 3
      min_count           = 3
      max_count           = 20
      enable_auto_scaling = true
      max_pods            = 50
      os_disk_size_gb     = 100
      priority            = "Regular"
      node_labels         = { "workload" = "general" }
      node_taints         = []
    }
    memory = {
      vm_size             = "Standard_E8s_v3"
      node_count          = 2
      min_count           = 2
      max_count           = 10
      enable_auto_scaling = true
      max_pods            = 30
      os_disk_size_gb     = 100
      priority            = "Regular"
      node_labels         = { "workload" = "memory-intensive" }
      node_taints         = ["workload=memory:NoSchedule"]
    }
  }

  availability_zones   = ["1", "2", "3"]
  enable_azure_ad_rbac = true
  admin_group_ids      = var.admin_group_ids
  enable_monitoring    = true
  log_retention_days   = 90
  auto_upgrade_channel = "stable"

  tags = local.common_tags
}

# Storage Module - Production configuration
module "storage" {
  source = "../../modules/storage"

  storage_account_name       = "st${local.project_name}prd${random_string.suffix.result}"
  resource_group_name        = azurerm_resource_group.main.name
  location                   = local.location

  account_tier     = "Standard"
  replication_type = "GZRS" # Geo-zone redundant for production
  access_tier      = "Hot"

  containers = {
    data      = { access_type = "private" }
    logs      = { access_type = "private" }
    backups   = { access_type = "private" }
    artifacts = { access_type = "private" }
  }

  enable_versioning           = true
  enable_change_feed          = true
  enable_soft_delete          = true
  soft_delete_retention_days  = 30
  enable_lifecycle_management = true
  enable_public_access        = false # No public access in prod
  enable_shared_key_access    = false # RBAC only

  enable_private_endpoint    = true
  private_endpoint_subnet_id = module.networking.subnet_ids["privateendpoints"]
  virtual_network_id         = module.networking.vnet_id
  create_private_dns_zone    = true

  enable_diagnostics         = true
  log_analytics_workspace_id = module.compute.log_analytics_workspace_id

  tags = local.common_tags
}

# Variables
variable "admin_group_ids" {
  description = "Azure AD group IDs for AKS admins"
  type        = list(string)
  default     = []
}

# Outputs
output "resource_group_name" {
  value = azurerm_resource_group.main.name
}

output "aks_cluster_name" {
  value = module.compute.cluster_name
}

output "aks_oidc_issuer_url" {
  value = module.compute.oidc_issuer_url
}

output "storage_account_name" {
  value = module.storage.storage_account_name
}

output "vnet_id" {
  value = module.networking.vnet_id
}
