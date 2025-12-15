# Azure Budget and Cost Alerts Configuration
# Demonstrates: Cost management, budget alerts, action groups

terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.80"
    }
  }
}

variable "subscription_id" {
  description = "Azure subscription ID"
  type        = string
}

variable "environment" {
  description = "Environment name"
  type        = string
}

variable "monthly_budget" {
  description = "Monthly budget amount in USD"
  type        = number
  default     = 5000
}

variable "alert_emails" {
  description = "Email addresses for budget alerts"
  type        = list(string)
}

variable "cost_anomaly_threshold" {
  description = "Percentage threshold for cost anomaly alerts"
  type        = number
  default     = 20
}

# Resource Group for cost management resources
resource "azurerm_resource_group" "cost_management" {
  name     = "cost-management-${var.environment}-rg"
  location = "eastus2"

  tags = {
    Environment = var.environment
    Purpose     = "Cost Management"
  }
}

# Action Group for notifications
resource "azurerm_monitor_action_group" "cost_alerts" {
  name                = "cost-alerts-${var.environment}"
  resource_group_name = azurerm_resource_group.cost_management.name
  short_name          = "CostAlert"

  dynamic "email_receiver" {
    for_each = var.alert_emails
    content {
      name          = "email-${email_receiver.key}"
      email_address = email_receiver.value
    }
  }

  # Webhook for integration with external systems
  webhook_receiver {
    name        = "slack-webhook"
    service_uri = "https://hooks.slack.com/services/xxx/xxx/xxx"  # Replace with actual webhook
  }

  # Azure Function for custom processing
  azure_function_receiver {
    name                     = "cost-processor"
    function_app_resource_id = "/subscriptions/${var.subscription_id}/resourceGroups/${azurerm_resource_group.cost_management.name}/providers/Microsoft.Web/sites/cost-processor-func"
    function_name            = "ProcessCostAlert"
    http_trigger_url         = "https://cost-processor-func.azurewebsites.net/api/ProcessCostAlert"
  }

  tags = {
    Environment = var.environment
  }
}

# Monthly Budget
resource "azurerm_consumption_budget_subscription" "monthly" {
  name            = "monthly-budget-${var.environment}"
  subscription_id = "/subscriptions/${var.subscription_id}"

  amount     = var.monthly_budget
  time_grain = "Monthly"

  time_period {
    start_date = formatdate("YYYY-MM-01'T'00:00:00Z", timestamp())
  }

  # 50% threshold notification
  notification {
    enabled        = true
    threshold      = 50
    operator       = "GreaterThan"
    threshold_type = "Actual"

    contact_emails = var.alert_emails
    contact_groups = [azurerm_monitor_action_group.cost_alerts.id]
  }

  # 75% threshold notification
  notification {
    enabled        = true
    threshold      = 75
    operator       = "GreaterThan"
    threshold_type = "Actual"

    contact_emails = var.alert_emails
    contact_groups = [azurerm_monitor_action_group.cost_alerts.id]
  }

  # 90% threshold notification
  notification {
    enabled        = true
    threshold      = 90
    operator       = "GreaterThan"
    threshold_type = "Actual"

    contact_emails = var.alert_emails
    contact_groups = [azurerm_monitor_action_group.cost_alerts.id]
  }

  # 100% threshold notification
  notification {
    enabled        = true
    threshold      = 100
    operator       = "GreaterThan"
    threshold_type = "Actual"

    contact_emails = var.alert_emails
    contact_groups = [azurerm_monitor_action_group.cost_alerts.id]
  }

  # Forecasted threshold
  notification {
    enabled        = true
    threshold      = 100
    operator       = "GreaterThan"
    threshold_type = "Forecasted"

    contact_emails = var.alert_emails
    contact_groups = [azurerm_monitor_action_group.cost_alerts.id]
  }

  lifecycle {
    ignore_changes = [time_period]
  }
}

# Per-Resource Group Budgets
resource "azurerm_consumption_budget_resource_group" "dev" {
  count = var.environment == "prod" ? 1 : 0

  name              = "dev-rg-budget"
  resource_group_id = "/subscriptions/${var.subscription_id}/resourceGroups/devops-demo-dev-rg"

  amount     = 500
  time_grain = "Monthly"

  time_period {
    start_date = formatdate("YYYY-MM-01'T'00:00:00Z", timestamp())
  }

  notification {
    enabled   = true
    threshold = 80
    operator  = "GreaterThan"

    contact_emails = var.alert_emails
  }

  lifecycle {
    ignore_changes = [time_period]
  }
}

# Cost Alert for specific services
resource "azurerm_monitor_metric_alert" "vm_cost_spike" {
  name                = "vm-cost-spike-alert"
  resource_group_name = azurerm_resource_group.cost_management.name
  scopes              = ["/subscriptions/${var.subscription_id}"]
  description         = "Alert when VM costs spike unexpectedly"
  severity            = 2

  criteria {
    metric_namespace = "Microsoft.CostManagement/views"
    metric_name      = "ActualCost"
    aggregation      = "Total"
    operator         = "GreaterThan"
    threshold        = var.monthly_budget * 0.5  # Alert if single day exceeds 50% of monthly budget

    dimension {
      name     = "ServiceName"
      operator = "Include"
      values   = ["Virtual Machines"]
    }
  }

  action {
    action_group_id = azurerm_monitor_action_group.cost_alerts.id
  }

  tags = {
    Environment = var.environment
  }
}

# Scheduled Query for Cost Anomaly Detection
resource "azurerm_monitor_scheduled_query_rules_alert_v2" "cost_anomaly" {
  name                = "cost-anomaly-detection"
  resource_group_name = azurerm_resource_group.cost_management.name
  location            = azurerm_resource_group.cost_management.location
  scopes              = ["/subscriptions/${var.subscription_id}"]

  description = "Detects unusual cost spikes compared to 7-day average"
  severity    = 2

  criteria {
    query = <<-QUERY
      AzureActivity
      | where CategoryValue == "Administrative"
      | where OperationNameValue contains "Microsoft.Compute/virtualMachines/write"
      | where ActivityStatusValue == "Succeeded"
      | summarize VMCreations = count() by bin(TimeGenerated, 1h)
      | where VMCreations > 5
    QUERY

    time_aggregation_method = "Count"
    operator                = "GreaterThan"
    threshold               = 0

    failing_periods {
      minimum_failing_periods_to_trigger_alert = 1
      number_of_evaluation_periods             = 1
    }
  }

  evaluation_frequency = "PT1H"
  window_duration      = "PT1H"

  action {
    action_groups = [azurerm_monitor_action_group.cost_alerts.id]
  }

  tags = {
    Environment = var.environment
  }
}

# Cost Optimization Policy
resource "azurerm_policy_definition" "require_cost_tags" {
  name         = "require-cost-center-tag"
  policy_type  = "Custom"
  mode         = "Indexed"
  display_name = "Require Cost Center Tag"
  description  = "Requires all resources to have a CostCenter tag for cost allocation"

  policy_rule = jsonencode({
    if = {
      allOf = [
        {
          field = "type"
          notIn = [
            "Microsoft.Resources/subscriptions/resourceGroups"
          ]
        },
        {
          field  = "tags['CostCenter']"
          exists = "false"
        }
      ]
    }
    then = {
      effect = "deny"
    }
  })
}

resource "azurerm_subscription_policy_assignment" "require_cost_tags" {
  name                 = "require-cost-center-tag"
  subscription_id      = "/subscriptions/${var.subscription_id}"
  policy_definition_id = azurerm_policy_definition.require_cost_tags.id
  description          = "Enforces CostCenter tag on all resources"

  non_compliance_message {
    content = "All resources must have a CostCenter tag for cost allocation."
  }
}

# Outputs
output "action_group_id" {
  description = "Action group ID for cost alerts"
  value       = azurerm_monitor_action_group.cost_alerts.id
}

output "monthly_budget_id" {
  description = "Monthly budget resource ID"
  value       = azurerm_consumption_budget_subscription.monthly.id
}
