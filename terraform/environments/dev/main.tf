# Development Environment Configuration
# Demonstrates: Environment-specific configuration, module composition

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

  # Remote backend configuration
  backend "azurerm" {
    resource_group_name  = "tfstate-rg"
    storage_account_name = "tfstatedevops"
    container_name       = "tfstate"
    key                  = "dev/terraform.tfstate"
  }
}

provider "azurerm" {
  features {
    key_vault {
      purge_soft_delete_on_destroy = true
    }
    resource_group {
      prevent_deletion_if_contains_resources = false
    }
  }
}

# Local variables
locals {
  environment  = "dev"
  project_name = "devops-demo"
  location     = "eastus2"

  common_tags = {
    Environment = local.environment
    Project     = local.project_name
    ManagedBy   = "Terraform"
    CostCenter  = "Development"
  }
}

# Resource Group
resource "azurerm_resource_group" "main" {
  name     = "${local.project_name}-${local.environment}-rg"
  location = local.location
  tags     = local.common_tags
}

# Random suffix for globally unique names
resource "random_string" "suffix" {
  length  = 6
  special = false
  upper   = false
}

# Networking Module
module "networking" {
  source = "../../modules/networking"

  project_name        = local.project_name
  environment         = local.environment
  location            = local.location
  resource_group_name = azurerm_resource_group.main.name

  vnet_address_space = ["10.0.0.0/16"]

  subnets = {
    aks = {
      address_prefix    = "10.0.1.0/22"
      service_endpoints = ["Microsoft.Sql", "Microsoft.Storage", "Microsoft.KeyVault"]
    }
    privateendpoints = {
      address_prefix    = "10.0.8.0/24"
      service_endpoints = []
    }
  }

  enable_nat_gateway = true
  enable_private_dns = true

  tags = local.common_tags
}

# Compute Module (AKS)
module "compute" {
  source = "../../modules/compute"

  cluster_name        = "${local.project_name}-${local.environment}-aks"
  environment         = local.environment
  location            = local.location
  resource_group_name = azurerm_resource_group.main.name
  subnet_id           = module.networking.subnet_ids["aks"]

  kubernetes_version = "1.28"
  sku_tier           = "Free" # Use Free tier for dev

  system_node_pool = {
    vm_size             = "Standard_D2s_v3" # Smaller VMs for dev
    node_count          = 1
    min_count           = 1
    max_count           = 3
    enable_auto_scaling = true
    max_pods            = 50
    os_disk_size_gb     = 50
  }

  user_node_pools = {
    workload = {
      vm_size             = "Standard_D2s_v3"
      node_count          = 1
      min_count           = 0
      max_count           = 3
      enable_auto_scaling = true
      max_pods            = 50
      os_disk_size_gb     = 50
      priority            = "Spot" # Use Spot instances for dev
      spot_max_price      = -1
      node_labels         = { "workload" = "dev" }
      node_taints         = ["kubernetes.azure.com/scalesetpriority=spot:NoSchedule"]
    }
  }

  enable_azure_ad_rbac = false # Disable for dev simplicity
  enable_monitoring    = true
  log_retention_days   = 7

  tags = local.common_tags
}

# Storage Module
module "storage" {
  source = "../../modules/storage"

  storage_account_name   = "st${local.project_name}${local.environment}${random_string.suffix.result}"
  resource_group_name    = azurerm_resource_group.main.name
  location               = local.location

  account_tier     = "Standard"
  replication_type = "LRS" # LRS for dev (cost savings)
  access_tier      = "Hot"

  containers = {
    data = { access_type = "private" }
    logs = { access_type = "private" }
    temp = { access_type = "private" }
  }

  enable_versioning           = false # Disable for dev
  enable_soft_delete          = true
  soft_delete_retention_days  = 7
  enable_lifecycle_management = true
  enable_public_access        = true # Allow public for dev
  enable_shared_key_access    = true

  enable_private_endpoint = false # Disable private endpoint for dev

  tags = local.common_tags
}

# Outputs
output "resource_group_name" {
  value = azurerm_resource_group.main.name
}

output "aks_cluster_name" {
  value = module.compute.cluster_name
}

output "aks_kube_config" {
  value     = module.compute.kube_config_raw
  sensitive = true
}

output "storage_account_name" {
  value = module.storage.storage_account_name
}
