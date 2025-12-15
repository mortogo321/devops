#!/usr/bin/env python3
"""
Auto-Scaling Scheduler for Cost Optimization
Demonstrates: Scheduled scaling, cost-aware autoscaling, resource scheduling
"""
import asyncio
import json
import logging
from datetime import datetime, time, timedelta
from typing import Dict, List, Optional
from dataclasses import dataclass
from enum import Enum
import argparse

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class ScaleAction(Enum):
    SCALE_UP = "scale_up"
    SCALE_DOWN = "scale_down"
    START = "start"
    STOP = "stop"


@dataclass
class ScheduleRule:
    name: str
    resource_type: str
    resource_selector: Dict  # Labels or resource IDs
    action: ScaleAction
    schedule_cron: str  # Cron expression
    target_replicas: Optional[int] = None
    timezone: str = "UTC"
    enabled: bool = True


@dataclass
class ScalingEvent:
    timestamp: datetime
    rule_name: str
    resource_id: str
    action: ScaleAction
    previous_state: Dict
    new_state: Dict
    success: bool
    error_message: Optional[str] = None


class KubernetesScaler:
    """
    Kubernetes-native scaler for cost optimization.
    Supports time-based scaling and resource scheduling.
    """

    def __init__(self, kubeconfig: str = None):
        """Initialize Kubernetes client."""
        try:
            from kubernetes import client, config
            if kubeconfig:
                config.load_kube_config(config_file=kubeconfig)
            else:
                try:
                    config.load_incluster_config()
                except config.ConfigException:
                    config.load_kube_config()

            self.apps_v1 = client.AppsV1Api()
            self.core_v1 = client.CoreV1Api()
            self.autoscaling_v1 = client.AutoscalingV1Api()
            self.k8s_available = True
        except Exception as e:
            logger.warning(f"Kubernetes not available: {e}")
            self.k8s_available = False

    def scale_deployment(self, name: str, namespace: str,
                         replicas: int) -> ScalingEvent:
        """Scale a deployment to the specified number of replicas."""
        logger.info(f"Scaling deployment {namespace}/{name} to {replicas} replicas")

        if not self.k8s_available:
            return self._mock_scaling_event(name, replicas)

        try:
            # Get current state
            deployment = self.apps_v1.read_namespaced_deployment(name, namespace)
            previous_replicas = deployment.spec.replicas

            # Scale
            deployment.spec.replicas = replicas
            self.apps_v1.patch_namespaced_deployment(
                name, namespace,
                {"spec": {"replicas": replicas}}
            )

            return ScalingEvent(
                timestamp=datetime.utcnow(),
                rule_name="manual",
                resource_id=f"{namespace}/{name}",
                action=ScaleAction.SCALE_UP if replicas > previous_replicas else ScaleAction.SCALE_DOWN,
                previous_state={"replicas": previous_replicas},
                new_state={"replicas": replicas},
                success=True
            )
        except Exception as e:
            return ScalingEvent(
                timestamp=datetime.utcnow(),
                rule_name="manual",
                resource_id=f"{namespace}/{name}",
                action=ScaleAction.SCALE_DOWN,
                previous_state={},
                new_state={"replicas": replicas},
                success=False,
                error_message=str(e)
            )

    def scale_to_zero(self, namespace: str, label_selector: str) -> List[ScalingEvent]:
        """Scale all matching deployments to zero (for dev/staging overnight)."""
        events = []

        if not self.k8s_available:
            return [self._mock_scaling_event("mock-deployment", 0)]

        deployments = self.apps_v1.list_namespaced_deployment(
            namespace, label_selector=label_selector
        )

        for deployment in deployments.items:
            event = self.scale_deployment(deployment.metadata.name, namespace, 0)
            events.append(event)

        logger.info(f"Scaled {len(events)} deployments to zero")
        return events

    def restore_from_annotation(self, namespace: str,
                                label_selector: str) -> List[ScalingEvent]:
        """Restore deployments to their original replica count from annotations."""
        events = []

        if not self.k8s_available:
            return [self._mock_scaling_event("mock-deployment", 3)]

        deployments = self.apps_v1.list_namespaced_deployment(
            namespace, label_selector=label_selector
        )

        for deployment in deployments.items:
            annotations = deployment.metadata.annotations or {}
            original_replicas = int(annotations.get("scheduler.devops/original-replicas", "1"))

            # Store current replicas before scaling up
            if deployment.spec.replicas == 0:
                if "scheduler.devops/original-replicas" not in annotations:
                    # Default to 1 if no annotation
                    original_replicas = 1

                event = self.scale_deployment(
                    deployment.metadata.name, namespace, original_replicas
                )
                events.append(event)

        logger.info(f"Restored {len(events)} deployments")
        return events

    def _mock_scaling_event(self, name: str, replicas: int) -> ScalingEvent:
        return ScalingEvent(
            timestamp=datetime.utcnow(),
            rule_name="mock",
            resource_id=f"default/{name}",
            action=ScaleAction.SCALE_DOWN if replicas == 0 else ScaleAction.SCALE_UP,
            previous_state={"replicas": 3},
            new_state={"replicas": replicas},
            success=True
        )


class CostAwareAutoscaler:
    """
    Cost-aware autoscaler that considers pricing when making scaling decisions.
    """

    # Pricing information (simplified)
    SPOT_DISCOUNT = 0.7  # 70% discount on spot instances
    RESERVED_DISCOUNT = 0.4  # 40% discount on reserved instances

    def __init__(self, scaler: KubernetesScaler):
        self.scaler = scaler
        self.scaling_history: List[ScalingEvent] = []

    def calculate_optimal_instance_mix(self, required_capacity: int,
                                       max_spot_percentage: float = 0.7) -> Dict:
        """
        Calculate optimal mix of on-demand, spot, and reserved instances.
        """
        # Reserved instances should handle baseline load
        baseline = int(required_capacity * 0.5)

        # Remaining capacity split between on-demand and spot
        remaining = required_capacity - baseline
        spot_count = int(remaining * max_spot_percentage)
        on_demand_count = remaining - spot_count

        # Calculate costs
        on_demand_cost = on_demand_count * 100  # Base cost
        spot_cost = spot_count * 100 * (1 - self.SPOT_DISCOUNT)
        reserved_cost = baseline * 100 * (1 - self.RESERVED_DISCOUNT)

        return {
            "on_demand": {
                "count": on_demand_count,
                "estimated_cost": on_demand_cost
            },
            "spot": {
                "count": spot_count,
                "estimated_cost": spot_cost
            },
            "reserved": {
                "count": baseline,
                "estimated_cost": reserved_cost
            },
            "total_capacity": required_capacity,
            "total_estimated_cost": on_demand_cost + spot_cost + reserved_cost,
            "savings_percentage": ((required_capacity * 100) -
                                   (on_demand_cost + spot_cost + reserved_cost)) / (required_capacity * 100) * 100
        }

    def should_scale_based_on_cost(self, current_replicas: int,
                                   cpu_utilization: float,
                                   memory_utilization: float,
                                   current_hour: int) -> Dict:
        """
        Make scaling decision considering both utilization and cost.
        """
        decision = {
            "should_scale": False,
            "direction": None,
            "target_replicas": current_replicas,
            "reason": ""
        }

        # Peak hours (9 AM - 6 PM) - more aggressive scaling up
        is_peak_hours = 9 <= current_hour <= 18

        # Off-peak hours - more aggressive scaling down
        is_off_peak = current_hour < 6 or current_hour > 22

        # Standard scaling thresholds
        scale_up_cpu = 70
        scale_down_cpu = 30

        # Adjust thresholds based on time
        if is_peak_hours:
            scale_up_cpu = 60  # Scale up earlier during peak
        elif is_off_peak:
            scale_down_cpu = 20  # Scale down more aggressively off-peak

        # Make decision
        if cpu_utilization > scale_up_cpu or memory_utilization > 80:
            decision["should_scale"] = True
            decision["direction"] = "up"
            decision["target_replicas"] = min(current_replicas + 2, 20)
            decision["reason"] = f"High utilization (CPU: {cpu_utilization}%, Memory: {memory_utilization}%)"

        elif cpu_utilization < scale_down_cpu and memory_utilization < 40:
            # Don't scale below minimum during peak
            min_replicas = 3 if is_peak_hours else 1
            if current_replicas > min_replicas:
                decision["should_scale"] = True
                decision["direction"] = "down"
                decision["target_replicas"] = max(current_replicas - 1, min_replicas)
                decision["reason"] = f"Low utilization (CPU: {cpu_utilization}%, Memory: {memory_utilization}%)"

        return decision


class ScheduledScaler:
    """
    Scheduled scaler for predictable cost optimization.
    """

    def __init__(self, scaler: KubernetesScaler):
        self.scaler = scaler
        self.rules: List[ScheduleRule] = []

    def add_rule(self, rule: ScheduleRule):
        """Add a scheduling rule."""
        self.rules.append(rule)
        logger.info(f"Added rule: {rule.name}")

    def load_rules_from_config(self, config_path: str):
        """Load rules from configuration file."""
        with open(config_path) as f:
            config = json.load(f)

        for rule_config in config.get("rules", []):
            rule = ScheduleRule(
                name=rule_config["name"],
                resource_type=rule_config["resource_type"],
                resource_selector=rule_config["selector"],
                action=ScaleAction(rule_config["action"]),
                schedule_cron=rule_config["schedule"],
                target_replicas=rule_config.get("target_replicas"),
                timezone=rule_config.get("timezone", "UTC"),
                enabled=rule_config.get("enabled", True)
            )
            self.add_rule(rule)

    def get_default_schedules(self) -> List[ScheduleRule]:
        """Return default cost-saving schedules."""
        return [
            # Scale down dev environment at night
            ScheduleRule(
                name="dev-nighttime-scale-down",
                resource_type="deployment",
                resource_selector={"namespace": "dev", "labels": "environment=dev"},
                action=ScaleAction.SCALE_DOWN,
                schedule_cron="0 22 * * 1-5",  # 10 PM Mon-Fri
                target_replicas=0,
                enabled=True
            ),
            # Scale up dev environment in the morning
            ScheduleRule(
                name="dev-morning-scale-up",
                resource_type="deployment",
                resource_selector={"namespace": "dev", "labels": "environment=dev"},
                action=ScaleAction.SCALE_UP,
                schedule_cron="0 7 * * 1-5",  # 7 AM Mon-Fri
                target_replicas=None,  # Restore from annotation
                enabled=True
            ),
            # Scale down dev on weekends
            ScheduleRule(
                name="dev-weekend-scale-down",
                resource_type="deployment",
                resource_selector={"namespace": "dev", "labels": "environment=dev"},
                action=ScaleAction.SCALE_DOWN,
                schedule_cron="0 22 * * 5",  # 10 PM Friday
                target_replicas=0,
                enabled=True
            ),
            # Scale up dev on Monday
            ScheduleRule(
                name="dev-monday-scale-up",
                resource_type="deployment",
                resource_selector={"namespace": "dev", "labels": "environment=dev"},
                action=ScaleAction.SCALE_UP,
                schedule_cron="0 7 * * 1",  # 7 AM Monday
                target_replicas=None,
                enabled=True
            ),
            # Staging - reduced capacity at night
            ScheduleRule(
                name="staging-night-reduce",
                resource_type="deployment",
                resource_selector={"namespace": "staging", "labels": "environment=staging"},
                action=ScaleAction.SCALE_DOWN,
                schedule_cron="0 23 * * *",  # 11 PM daily
                target_replicas=1,
                enabled=True
            ),
        ]


def generate_sample_config():
    """Generate a sample configuration file."""
    config = {
        "rules": [
            {
                "name": "dev-nighttime-scale-down",
                "resource_type": "deployment",
                "selector": {
                    "namespace": "dev",
                    "labels": "environment=dev"
                },
                "action": "scale_down",
                "schedule": "0 22 * * 1-5",
                "target_replicas": 0,
                "timezone": "America/New_York",
                "enabled": True
            },
            {
                "name": "dev-morning-scale-up",
                "resource_type": "deployment",
                "selector": {
                    "namespace": "dev",
                    "labels": "environment=dev"
                },
                "action": "scale_up",
                "schedule": "0 7 * * 1-5",
                "target_replicas": None,
                "timezone": "America/New_York",
                "enabled": True
            }
        ],
        "settings": {
            "dry_run": False,
            "notification_webhook": "https://hooks.slack.com/services/xxx",
            "min_replicas_during_business_hours": 2
        }
    }
    return config


def main():
    parser = argparse.ArgumentParser(description="Cost-Aware Autoscaling Scheduler")
    parser.add_argument("--config", "-c", help="Configuration file path")
    parser.add_argument("--generate-config", action="store_true",
                        help="Generate sample configuration")
    parser.add_argument("--action", choices=["scale-down", "scale-up", "status"],
                        help="Manual action to perform")
    parser.add_argument("--namespace", default="dev", help="Target namespace")
    parser.add_argument("--selector", default="environment=dev", help="Label selector")
    args = parser.parse_args()

    if args.generate_config:
        config = generate_sample_config()
        print(json.dumps(config, indent=2))
        return

    scaler = KubernetesScaler()
    scheduler = ScheduledScaler(scaler)
    cost_scaler = CostAwareAutoscaler(scaler)

    if args.config:
        scheduler.load_rules_from_config(args.config)
    else:
        for rule in scheduler.get_default_schedules():
            scheduler.add_rule(rule)

    if args.action == "scale-down":
        events = scaler.scale_to_zero(args.namespace, args.selector)
        for event in events:
            print(f"Scaled {event.resource_id}: {event.previous_state} -> {event.new_state}")

    elif args.action == "scale-up":
        events = scaler.restore_from_annotation(args.namespace, args.selector)
        for event in events:
            print(f"Restored {event.resource_id}: {event.previous_state} -> {event.new_state}")

    elif args.action == "status":
        # Show current state and recommendations
        instance_mix = cost_scaler.calculate_optimal_instance_mix(10)
        print("\nOptimal Instance Mix for 10 replicas:")
        print(json.dumps(instance_mix, indent=2))

        decision = cost_scaler.should_scale_based_on_cost(
            current_replicas=5,
            cpu_utilization=45,
            memory_utilization=30,
            current_hour=datetime.now().hour
        )
        print("\nScaling Decision:")
        print(json.dumps(decision, indent=2))


if __name__ == "__main__":
    main()
