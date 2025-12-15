#!/usr/bin/env python3
"""
Azure Resource Optimizer
Demonstrates: Cloud resource optimization, cost management, right-sizing
"""
import asyncio
import json
import logging
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Tuple
from enum import Enum

# Azure SDK imports
try:
    from azure.identity import DefaultAzureCredential
    from azure.mgmt.compute import ComputeManagementClient
    from azure.mgmt.monitor import MonitorManagementClient
    from azure.mgmt.costmanagement import CostManagementClient
    from azure.mgmt.resource import ResourceManagementClient
    from azure.mgmt.advisor import AdvisorManagementClient
    AZURE_AVAILABLE = True
except ImportError:
    AZURE_AVAILABLE = False
    print("Azure SDK not installed. Running in mock mode.")

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class RecommendationType(Enum):
    RIGHTSIZE = "rightsize"
    SHUTDOWN = "shutdown"
    RESERVED_INSTANCE = "reserved_instance"
    SPOT_INSTANCE = "spot_instance"
    STORAGE_TIER = "storage_tier"
    DELETE_UNUSED = "delete_unused"


@dataclass
class ResourceMetrics:
    resource_id: str
    resource_name: str
    resource_type: str
    avg_cpu_percent: float
    max_cpu_percent: float
    avg_memory_percent: float
    max_memory_percent: float
    avg_network_in_bytes: float
    avg_network_out_bytes: float
    collection_period_hours: int


@dataclass
class OptimizationRecommendation:
    resource_id: str
    resource_name: str
    recommendation_type: RecommendationType
    current_config: str
    recommended_config: str
    estimated_monthly_savings: float
    confidence: float
    reason: str
    impact: str


@dataclass
class CostAnalysis:
    resource_group: str
    total_cost: float
    cost_by_service: Dict[str, float]
    cost_trend: str  # increasing, decreasing, stable
    top_cost_resources: List[Dict]


class AzureResourceOptimizer:
    """
    Azure resource optimizer for cost reduction and performance improvement.
    Analyzes VM utilization, storage, and provides right-sizing recommendations.
    """

    # VM size mappings for right-sizing
    VM_SIZE_HIERARCHY = {
        "Standard_B1s": {"cpu": 1, "memory": 1, "cost_factor": 0.2},
        "Standard_B2s": {"cpu": 2, "memory": 4, "cost_factor": 0.4},
        "Standard_D2s_v3": {"cpu": 2, "memory": 8, "cost_factor": 0.6},
        "Standard_D4s_v3": {"cpu": 4, "memory": 16, "cost_factor": 1.0},
        "Standard_D8s_v3": {"cpu": 8, "memory": 32, "cost_factor": 2.0},
        "Standard_D16s_v3": {"cpu": 16, "memory": 64, "cost_factor": 4.0},
        "Standard_E2s_v3": {"cpu": 2, "memory": 16, "cost_factor": 0.7},
        "Standard_E4s_v3": {"cpu": 4, "memory": 32, "cost_factor": 1.3},
        "Standard_E8s_v3": {"cpu": 8, "memory": 64, "cost_factor": 2.6},
    }

    def __init__(self, subscription_id: str):
        """Initialize Azure clients."""
        self.subscription_id = subscription_id

        if not AZURE_AVAILABLE:
            logger.warning("Running in mock mode")
            return

        self.credential = DefaultAzureCredential()
        self.compute_client = ComputeManagementClient(self.credential, subscription_id)
        self.monitor_client = MonitorManagementClient(self.credential, subscription_id)
        self.resource_client = ResourceManagementClient(self.credential, subscription_id)

    def get_vm_metrics(self, resource_id: str, hours: int = 168) -> ResourceMetrics:
        """
        Get VM metrics for the specified period (default 7 days).
        Collects CPU, memory, and network metrics.
        """
        if not AZURE_AVAILABLE:
            return self._mock_vm_metrics(resource_id)

        end_time = datetime.utcnow()
        start_time = end_time - timedelta(hours=hours)

        # Query CPU metrics
        cpu_metrics = self.monitor_client.metrics.list(
            resource_id,
            timespan=f"{start_time.isoformat()}/{end_time.isoformat()}",
            interval="PT1H",
            metricnames="Percentage CPU",
            aggregation="Average,Maximum"
        )

        # Query memory metrics (requires Azure Monitor Agent)
        memory_metrics = self.monitor_client.metrics.list(
            resource_id,
            timespan=f"{start_time.isoformat()}/{end_time.isoformat()}",
            interval="PT1H",
            metricnames="Available Memory Bytes",
            aggregation="Average,Maximum"
        )

        # Query network metrics
        network_metrics = self.monitor_client.metrics.list(
            resource_id,
            timespan=f"{start_time.isoformat()}/{end_time.isoformat()}",
            interval="PT1H",
            metricnames="Network In Total,Network Out Total",
            aggregation="Average"
        )

        # Process metrics
        cpu_values = [d.average for ts in cpu_metrics.value
                      for d in ts.timeseries[0].data if d.average]
        cpu_max_values = [d.maximum for ts in cpu_metrics.value
                         for d in ts.timeseries[0].data if d.maximum]

        return ResourceMetrics(
            resource_id=resource_id,
            resource_name=resource_id.split("/")[-1],
            resource_type="VirtualMachine",
            avg_cpu_percent=sum(cpu_values) / len(cpu_values) if cpu_values else 0,
            max_cpu_percent=max(cpu_max_values) if cpu_max_values else 0,
            avg_memory_percent=0,  # Requires additional setup
            max_memory_percent=0,
            avg_network_in_bytes=0,
            avg_network_out_bytes=0,
            collection_period_hours=hours
        )

    def analyze_vm_utilization(self, metrics: ResourceMetrics) -> List[OptimizationRecommendation]:
        """
        Analyze VM utilization and generate recommendations.
        """
        recommendations = []

        # Check for underutilized VMs (candidates for right-sizing)
        if metrics.avg_cpu_percent < 20 and metrics.max_cpu_percent < 50:
            recommendations.append(OptimizationRecommendation(
                resource_id=metrics.resource_id,
                resource_name=metrics.resource_name,
                recommendation_type=RecommendationType.RIGHTSIZE,
                current_config="Current size",
                recommended_config="Smaller size (reduce by 1 tier)",
                estimated_monthly_savings=50.0,  # Calculate based on actual pricing
                confidence=0.85,
                reason=f"Average CPU usage is {metrics.avg_cpu_percent:.1f}% over {metrics.collection_period_hours}h",
                impact="Low risk - VM is significantly underutilized"
            ))

        # Check for idle VMs (candidates for shutdown/deletion)
        if metrics.avg_cpu_percent < 5 and metrics.max_cpu_percent < 10:
            recommendations.append(OptimizationRecommendation(
                resource_id=metrics.resource_id,
                resource_name=metrics.resource_name,
                recommendation_type=RecommendationType.SHUTDOWN,
                current_config="Running 24/7",
                recommended_config="Schedule shutdown or delete",
                estimated_monthly_savings=150.0,
                confidence=0.90,
                reason=f"VM appears idle with {metrics.avg_cpu_percent:.1f}% average CPU",
                impact="Medium - Verify VM is not needed before action"
            ))

        # Check for consistent workloads (candidates for reserved instances)
        if 30 < metrics.avg_cpu_percent < 70 and metrics.max_cpu_percent < 90:
            recommendations.append(OptimizationRecommendation(
                resource_id=metrics.resource_id,
                resource_name=metrics.resource_name,
                recommendation_type=RecommendationType.RESERVED_INSTANCE,
                current_config="Pay-as-you-go",
                recommended_config="1-year reserved instance",
                estimated_monthly_savings=100.0,
                confidence=0.75,
                reason="Consistent workload pattern detected",
                impact="Low - Requires commitment but significant savings"
            ))

        return recommendations

    def get_advisor_recommendations(self) -> List[Dict]:
        """
        Get Azure Advisor cost recommendations.
        """
        if not AZURE_AVAILABLE:
            return self._mock_advisor_recommendations()

        advisor_client = AdvisorManagementClient(self.credential, self.subscription_id)
        recommendations = advisor_client.recommendations.list(
            filter="Category eq 'Cost'"
        )

        return [
            {
                "id": rec.id,
                "category": rec.category,
                "impact": rec.impact,
                "impacted_field": rec.impacted_field,
                "impacted_value": rec.impacted_value,
                "short_description": rec.short_description.problem if rec.short_description else "",
                "extended_properties": rec.extended_properties
            }
            for rec in recommendations
        ]

    def get_cost_analysis(self, resource_group: str = None,
                          days: int = 30) -> CostAnalysis:
        """
        Get cost analysis for the subscription or resource group.
        """
        if not AZURE_AVAILABLE:
            return self._mock_cost_analysis(resource_group)

        cost_client = CostManagementClient(self.credential)

        scope = f"/subscriptions/{self.subscription_id}"
        if resource_group:
            scope += f"/resourceGroups/{resource_group}"

        end_date = datetime.utcnow().date()
        start_date = end_date - timedelta(days=days)

        # Query cost by service
        query_result = cost_client.query.usage(
            scope=scope,
            parameters={
                "type": "ActualCost",
                "timeframe": "Custom",
                "timePeriod": {
                    "from": start_date.isoformat(),
                    "to": end_date.isoformat()
                },
                "dataset": {
                    "granularity": "Daily",
                    "aggregation": {
                        "totalCost": {
                            "name": "Cost",
                            "function": "Sum"
                        }
                    },
                    "grouping": [
                        {
                            "type": "Dimension",
                            "name": "ServiceName"
                        }
                    ]
                }
            }
        )

        # Process results
        cost_by_service = {}
        total_cost = 0
        for row in query_result.rows:
            service = row[1]
            cost = row[0]
            cost_by_service[service] = cost_by_service.get(service, 0) + cost
            total_cost += cost

        return CostAnalysis(
            resource_group=resource_group or "subscription",
            total_cost=total_cost,
            cost_by_service=cost_by_service,
            cost_trend="stable",  # Calculate based on historical data
            top_cost_resources=[]
        )

    def find_unused_resources(self) -> List[Dict]:
        """
        Find unused resources that can be deleted.
        - Unattached disks
        - Unused public IPs
        - Empty resource groups
        - Orphaned NICs
        """
        unused = []

        if not AZURE_AVAILABLE:
            return self._mock_unused_resources()

        # Find unattached managed disks
        disks = self.compute_client.disks.list()
        for disk in disks:
            if disk.managed_by is None and disk.disk_state == "Unattached":
                unused.append({
                    "resource_id": disk.id,
                    "resource_name": disk.name,
                    "resource_type": "Disk",
                    "reason": "Unattached managed disk",
                    "size_gb": disk.disk_size_gb,
                    "created_date": disk.time_created.isoformat() if disk.time_created else None
                })

        # Find unattached NICs
        from azure.mgmt.network import NetworkManagementClient
        network_client = NetworkManagementClient(self.credential, self.subscription_id)

        nics = network_client.network_interfaces.list_all()
        for nic in nics:
            if nic.virtual_machine is None:
                unused.append({
                    "resource_id": nic.id,
                    "resource_name": nic.name,
                    "resource_type": "NetworkInterface",
                    "reason": "Unattached network interface"
                })

        # Find unused public IPs
        public_ips = network_client.public_ip_addresses.list_all()
        for ip in public_ips:
            if ip.ip_configuration is None:
                unused.append({
                    "resource_id": ip.id,
                    "resource_name": ip.name,
                    "resource_type": "PublicIP",
                    "reason": "Unattached public IP"
                })

        return unused

    def generate_optimization_report(self) -> Dict:
        """
        Generate a comprehensive optimization report.
        """
        logger.info("Generating optimization report...")

        report = {
            "generated_at": datetime.utcnow().isoformat(),
            "subscription_id": self.subscription_id,
            "recommendations": [],
            "unused_resources": [],
            "advisor_recommendations": [],
            "summary": {}
        }

        # Get VM recommendations
        if AZURE_AVAILABLE:
            vms = self.compute_client.virtual_machines.list_all()
            for vm in vms:
                metrics = self.get_vm_metrics(vm.id)
                recommendations = self.analyze_vm_utilization(metrics)
                report["recommendations"].extend([asdict(r) for r in recommendations])

        # Get unused resources
        report["unused_resources"] = self.find_unused_resources()

        # Get Advisor recommendations
        report["advisor_recommendations"] = self.get_advisor_recommendations()

        # Calculate summary
        total_savings = sum(r.get("estimated_monthly_savings", 0)
                           for r in report["recommendations"])
        report["summary"] = {
            "total_recommendations": len(report["recommendations"]),
            "total_unused_resources": len(report["unused_resources"]),
            "total_advisor_recommendations": len(report["advisor_recommendations"]),
            "estimated_monthly_savings": total_savings,
            "estimated_annual_savings": total_savings * 12
        }

        return report

    # Mock methods for testing without Azure
    def _mock_vm_metrics(self, resource_id: str) -> ResourceMetrics:
        return ResourceMetrics(
            resource_id=resource_id,
            resource_name="mock-vm",
            resource_type="VirtualMachine",
            avg_cpu_percent=15.5,
            max_cpu_percent=45.0,
            avg_memory_percent=30.0,
            max_memory_percent=55.0,
            avg_network_in_bytes=1000000,
            avg_network_out_bytes=500000,
            collection_period_hours=168
        )

    def _mock_advisor_recommendations(self) -> List[Dict]:
        return [
            {
                "id": "/subscriptions/xxx/recommendations/1",
                "category": "Cost",
                "impact": "Medium",
                "impacted_field": "VirtualMachine",
                "impacted_value": "vm-underutilized-01",
                "short_description": "Right-size underutilized virtual machine"
            }
        ]

    def _mock_cost_analysis(self, resource_group: str = None) -> CostAnalysis:
        return CostAnalysis(
            resource_group=resource_group or "subscription",
            total_cost=5000.00,
            cost_by_service={
                "Virtual Machines": 2500.00,
                "Storage": 800.00,
                "Networking": 500.00,
                "Databases": 700.00,
                "Other": 500.00
            },
            cost_trend="stable",
            top_cost_resources=[]
        )

    def _mock_unused_resources(self) -> List[Dict]:
        return [
            {
                "resource_id": "/subscriptions/xxx/disks/orphaned-disk-01",
                "resource_name": "orphaned-disk-01",
                "resource_type": "Disk",
                "reason": "Unattached managed disk",
                "size_gb": 128
            },
            {
                "resource_id": "/subscriptions/xxx/publicIPs/unused-ip-01",
                "resource_name": "unused-ip-01",
                "resource_type": "PublicIP",
                "reason": "Unattached public IP"
            }
        ]


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Azure Resource Optimizer")
    parser.add_argument("--subscription", "-s", required=True, help="Azure subscription ID")
    parser.add_argument("--output", "-o", default="optimization_report.json", help="Output file")
    parser.add_argument("--resource-group", "-g", help="Specific resource group to analyze")
    args = parser.parse_args()

    optimizer = AzureResourceOptimizer(args.subscription)
    report = optimizer.generate_optimization_report()

    # Save report
    with open(args.output, "w") as f:
        json.dump(report, f, indent=2)

    # Print summary
    print("\n" + "=" * 60)
    print("Azure Resource Optimization Report")
    print("=" * 60)
    print(f"Generated: {report['generated_at']}")
    print(f"Total Recommendations: {report['summary']['total_recommendations']}")
    print(f"Unused Resources Found: {report['summary']['total_unused_resources']}")
    print(f"Estimated Monthly Savings: ${report['summary']['estimated_monthly_savings']:.2f}")
    print(f"Estimated Annual Savings: ${report['summary']['estimated_annual_savings']:.2f}")
    print(f"\nFull report saved to: {args.output}")


if __name__ == "__main__":
    main()
