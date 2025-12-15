# DevOps Engineer Portfolio

A comprehensive DevOps portfolio demonstrating expertise in Python, Terraform, Kubernetes, CI/CD, and cloud resource optimization.

## Skills Demonstrated

| Requirement | Implementation |
|-------------|----------------|
| **Python & Ecosystem** | FastAPI REST API, PySpark ETL pipelines, async automation scripts |
| **Terraform IaC** | Modular Azure infrastructure with multi-environment configs |
| **Distributed Systems** | AKS with HA, autoscaling, workload identity, zone redundancy |
| **CI/CD (GitHub Actions)** | Multi-stage pipelines, security scanning, canary deployments |
| **Cloud Optimization** | Cost analysis, right-sizing, scheduled scaling, budget alerts |

## Project Structure

```
devops/
├── python/                         # Python Applications & Scripts
│   ├── fastapi/                    # REST API with metrics & health checks
│   ├── pyspark/                    # Distributed data processing pipeline
│   └── scripts/                    # DevOps automation tools
│
├── terraform/                      # Infrastructure as Code
│   ├── modules/                    # Reusable Terraform modules
│   │   ├── networking/             # VNet, subnets, NSGs, NAT Gateway
│   │   ├── compute/                # AKS cluster configuration
│   │   └── storage/                # Storage with lifecycle management
│   └── environments/               # Environment-specific configs
│       ├── dev/                    # Cost-optimized (Spot instances)
│       └── prod/                   # HA config (multi-zone, GZRS)
│
├── kubernetes/                     # Kubernetes Manifests
│   ├── deployments/                # Production-ready deployments
│   ├── services/                   # Services, Ingress, NetworkPolicies
│   ├── configmaps/                 # ConfigMaps, Secrets, RBAC
│   └── helm/app/                   # Complete Helm chart
│
├── cicd/github-actions/            # CI/CD Pipelines
│   ├── ci-pipeline.yml             # Build, test, security scanning
│   ├── cd-pipeline.yml             # Multi-env deployments
│   └── terraform-pipeline.yml      # IaC automation
│
└── cloud-optimization/             # Cost Management
    ├── azure/                      # Resource optimization tools
    └── cost-management/            # Budget alerts & scheduling
```

---

## Python Applications

### FastAPI Metrics API

Production-ready REST API with Prometheus metrics integration.

```bash
cd python/fastapi
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

**Features:**
- Health & readiness endpoints for Kubernetes probes
- Prometheus-compatible metrics endpoint
- Async background task processing
- Deployment tracking API
- Multi-stage Docker build with non-root user

**Endpoints:**
| Endpoint | Method | Description |
|----------|--------|-------------|
| `/health` | GET | Liveness probe |
| `/ready` | GET | Readiness probe |
| `/metrics` | GET/POST | Metrics ingestion & retrieval |
| `/metrics/prometheus` | GET | Prometheus scrape endpoint |
| `/deployments` | GET/POST | Deployment tracking |

### PySpark Data Pipeline

Distributed log processing pipeline for infrastructure metrics.

```bash
cd python/pyspark
pip install -r requirements.txt
python data_pipeline.py
```

**Features:**
- Spark SQL adaptive query execution
- Service-level metrics aggregation
- Anomaly detection with rolling averages
- SLI/SLO calculation
- Partitioned Parquet/Delta Lake output

### Automation Scripts

#### Health Checker
```bash
python scripts/health_checker.py --output json --timeout 10
```
- Async concurrent health checks
- Configurable service endpoints
- CI/CD integration with exit codes

#### Deployment Manager
```bash
python scripts/deployment_manager.py deploy \
  --name myapp --namespace prod --image myapp:v1.2.0 --strategy canary
```
- Rolling & canary deployments
- Automatic rollback on failure
- Rollout status monitoring

---

## Terraform Infrastructure

### Modules

#### Networking Module
```hcl
module "networking" {
  source = "./modules/networking"

  project_name = "myproject"
  environment  = "prod"
  location     = "eastus2"

  subnets = {
    aks = { address_prefix = "10.0.1.0/22" }
    db  = { address_prefix = "10.0.8.0/24" }
  }

  enable_nat_gateway = true
  enable_private_dns = true
}
```

#### Compute Module (AKS)
```hcl
module "compute" {
  source = "./modules/compute"

  cluster_name       = "myproject-prod-aks"
  kubernetes_version = "1.28"
  sku_tier           = "Standard"

  system_node_pool = {
    vm_size             = "Standard_D4s_v3"
    enable_auto_scaling = true
    min_count           = 3
    max_count           = 5
  }

  user_node_pools = {
    workload = {
      vm_size   = "Standard_D8s_v3"
      min_count = 3
      max_count = 20
      priority  = "Regular"
    }
    spot = {
      vm_size        = "Standard_D4s_v3"
      priority       = "Spot"
      spot_max_price = -1
    }
  }
}
```

#### Storage Module
```hcl
module "storage" {
  source = "./modules/storage"

  storage_account_name        = "mystorageaccount"
  replication_type            = "GZRS"
  enable_versioning           = true
  enable_lifecycle_management = true
  enable_private_endpoint     = true
}
```

### Deploy Infrastructure

```bash
# Development
cd terraform/environments/dev
terraform init
terraform plan
terraform apply

# Production
cd terraform/environments/prod
terraform init
terraform plan -var="admin_group_ids=[\"xxx-xxx-xxx\"]"
terraform apply
```

---

## Kubernetes

### Raw Manifests

```bash
# Create namespace
kubectl create namespace devops

# Apply configurations
kubectl apply -f kubernetes/configmaps/
kubectl apply -f kubernetes/deployments/
kubectl apply -f kubernetes/services/
```

### Helm Chart

```bash
# Install
helm install devops-api kubernetes/helm/app \
  --namespace devops \
  --set image.tag=v1.0.0 \
  --set environment=prod \
  --set autoscaling.enabled=true

# Upgrade
helm upgrade devops-api kubernetes/helm/app \
  --set image.tag=v1.1.0

# Values override
helm install devops-api kubernetes/helm/app \
  -f values-prod.yaml
```

**Helm Features:**
- Horizontal Pod Autoscaler (CPU/Memory/Custom metrics)
- Pod Disruption Budget
- Network Policies
- ConfigMap checksum for rolling updates
- Topology spread constraints

---

## CI/CD Pipelines

### CI Pipeline (`ci-pipeline.yml`)

```yaml
# Triggers on push/PR to main/develop
# Jobs: lint → test → terraform-validate → docker-build → integration-tests
```

**Stages:**
1. **Lint & Static Analysis** - Ruff, MyPy, Bandit
2. **Unit Tests** - pytest with coverage (Python 3.10-3.12 matrix)
3. **Terraform Validation** - fmt, validate, tfsec, Checkov
4. **Docker Build** - Multi-arch, Trivy scanning, GHCR push
5. **Integration Tests** - PostgreSQL & Redis services

### CD Pipeline (`cd-pipeline.yml`)

```yaml
# Triggers after CI success or manual dispatch
# Environments: dev → staging → prod (with approvals)
```

**Features:**
- Automatic dev deployment on main merge
- Canary deployments (10% → 100%)
- Automatic rollback on failure
- Slack notifications
- Helm-based deployments

### Terraform Pipeline (`terraform-pipeline.yml`)

```yaml
# Triggers on terraform/ path changes
# Parallel plan for all environments
# Manual apply with approvals
```

**Features:**
- Drift detection (scheduled)
- PR comments with plan output
- Environment-specific approvals
- Automatic issue creation for drift

---

## Cloud Optimization

### Resource Optimizer

Analyzes Azure resources and provides cost-saving recommendations.

```bash
cd cloud-optimization/azure
python resource_optimizer.py --subscription <subscription-id> --output report.json
```

**Analysis:**
- VM right-sizing based on utilization
- Idle resource detection
- Reserved instance recommendations
- Unattached disk/NIC/IP identification
- Azure Advisor integration

**Sample Output:**
```
============================================================
Azure Resource Optimization Report
============================================================
Total Recommendations: 12
Unused Resources Found: 5
Estimated Monthly Savings: $450.00
Estimated Annual Savings: $5,400.00
```

### Budget Alerts (Terraform)

```bash
cd cloud-optimization/cost-management
terraform apply -var="monthly_budget=5000" -var="alert_emails=[\"team@example.com\"]"
```

**Features:**
- Multi-threshold alerts (50%, 75%, 90%, 100%)
- Forecasted cost alerts
- Cost anomaly detection
- Slack webhook integration
- Cost Center tag enforcement policy

### Autoscaling Scheduler

Schedule-based scaling for cost optimization.

```bash
# Scale down dev at night
python autoscaling_scheduler.py --action scale-down --namespace dev

# Scale up in morning
python autoscaling_scheduler.py --action scale-up --namespace dev

# View optimal instance mix
python autoscaling_scheduler.py --action status
```

**Cost Savings Example:**
```json
{
  "on_demand": { "count": 2, "cost": 200 },
  "spot": { "count": 3, "cost": 90 },
  "reserved": { "count": 5, "cost": 300 },
  "total_capacity": 10,
  "savings_percentage": 41.0
}
```

---

## Quick Start

### Prerequisites

- Python 3.10+
- Terraform 1.6+
- kubectl & Helm 3
- Azure CLI (for cloud resources)
- Docker (for container builds)

### Local Development

```bash
# 1. Start FastAPI locally
cd python/fastapi
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload

# 2. Validate Terraform
cd terraform/modules/networking
terraform init -backend=false
terraform validate

# 3. Test Helm chart
cd kubernetes/helm/app
helm template . --debug

# 4. Run optimization report
cd cloud-optimization/azure
python resource_optimizer.py --subscription mock-id
```

### Deploy to Azure

```bash
# 1. Login to Azure
az login
az account set --subscription <subscription-id>

# 2. Deploy infrastructure
cd terraform/environments/dev
terraform init
terraform apply

# 3. Get AKS credentials
az aks get-credentials --resource-group devops-demo-dev-rg --name devops-demo-dev-aks

# 4. Deploy application
helm install devops-api kubernetes/helm/app --namespace devops --create-namespace
```

---

## Architecture Highlights

### High Availability
- Multi-zone AKS deployment
- Pod anti-affinity rules
- Topology spread constraints
- Pod Disruption Budgets

### Security
- Network policies for traffic isolation
- Workload identity (no stored credentials)
- Private endpoints for storage
- Non-root container execution
- Read-only root filesystem

### Cost Optimization
- Spot instances for dev/test
- Reserved instances for baseline
- Scheduled scaling (nights/weekends)
- Right-sizing recommendations
- Lifecycle policies for storage

### Observability
- Prometheus metrics integration
- Container Insights (Azure Monitor)
- Structured JSON logging
- Health/readiness probes
- Distributed tracing ready

---

## License

MIT License - Feel free to use this as a reference for your DevOps implementations.
