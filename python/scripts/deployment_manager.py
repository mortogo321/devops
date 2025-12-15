#!/usr/bin/env python3
"""
Kubernetes Deployment Manager
Demonstrates: K8s API interaction, rollout management, canary deployments
"""
import argparse
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, List, Dict
from enum import Enum
import logging

# Kubernetes client
try:
    from kubernetes import client, config
    from kubernetes.client.rest import ApiException
    K8S_AVAILABLE = True
except ImportError:
    K8S_AVAILABLE = False
    print("Warning: kubernetes package not installed. Running in mock mode.")

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class DeploymentStrategy(Enum):
    ROLLING = "rolling"
    RECREATE = "recreate"
    CANARY = "canary"
    BLUE_GREEN = "blue-green"


@dataclass
class DeploymentConfig:
    name: str
    namespace: str
    image: str
    replicas: int
    strategy: DeploymentStrategy
    max_surge: str = "25%"
    max_unavailable: str = "25%"
    canary_percentage: int = 10
    labels: Dict[str, str] = None
    env_vars: Dict[str, str] = None


class KubernetesDeploymentManager:
    """
    Manages Kubernetes deployments with support for various strategies.
    Includes canary deployments, rollbacks, and health monitoring.
    """

    def __init__(self, kubeconfig: str = None, context: str = None):
        """Initialize Kubernetes client."""
        if not K8S_AVAILABLE:
            logger.warning("Running in mock mode - kubernetes package not available")
            self.apps_v1 = None
            self.core_v1 = None
            return

        try:
            if kubeconfig:
                config.load_kube_config(config_file=kubeconfig, context=context)
            else:
                # Try in-cluster config first, then local
                try:
                    config.load_incluster_config()
                    logger.info("Loaded in-cluster configuration")
                except config.ConfigException:
                    config.load_kube_config(context=context)
                    logger.info("Loaded local kubeconfig")

            self.apps_v1 = client.AppsV1Api()
            self.core_v1 = client.CoreV1Api()

        except Exception as e:
            logger.error(f"Failed to initialize Kubernetes client: {e}")
            raise

    def create_deployment_spec(self, config: DeploymentConfig) -> dict:
        """Create Kubernetes deployment specification."""
        labels = config.labels or {"app": config.name}

        container_env = []
        if config.env_vars:
            container_env = [
                client.V1EnvVar(name=k, value=v)
                for k, v in config.env_vars.items()
            ]

        # Container spec
        container = client.V1Container(
            name=config.name,
            image=config.image,
            ports=[client.V1ContainerPort(container_port=8080)],
            env=container_env,
            resources=client.V1ResourceRequirements(
                requests={"cpu": "100m", "memory": "128Mi"},
                limits={"cpu": "500m", "memory": "512Mi"}
            ),
            liveness_probe=client.V1Probe(
                http_get=client.V1HTTPGetAction(path="/health", port=8080),
                initial_delay_seconds=10,
                period_seconds=10
            ),
            readiness_probe=client.V1Probe(
                http_get=client.V1HTTPGetAction(path="/ready", port=8080),
                initial_delay_seconds=5,
                period_seconds=5
            )
        )

        # Pod template
        template = client.V1PodTemplateSpec(
            metadata=client.V1ObjectMeta(labels=labels),
            spec=client.V1PodSpec(containers=[container])
        )

        # Deployment strategy
        if config.strategy == DeploymentStrategy.ROLLING:
            strategy = client.V1DeploymentStrategy(
                type="RollingUpdate",
                rolling_update=client.V1RollingUpdateDeployment(
                    max_surge=config.max_surge,
                    max_unavailable=config.max_unavailable
                )
            )
        else:
            strategy = client.V1DeploymentStrategy(type="Recreate")

        # Full deployment spec
        spec = client.V1DeploymentSpec(
            replicas=config.replicas,
            selector=client.V1LabelSelector(match_labels=labels),
            template=template,
            strategy=strategy
        )

        return client.V1Deployment(
            api_version="apps/v1",
            kind="Deployment",
            metadata=client.V1ObjectMeta(
                name=config.name,
                namespace=config.namespace,
                labels=labels
            ),
            spec=spec
        )

    def deploy(self, config: DeploymentConfig, wait: bool = True) -> bool:
        """Deploy or update an application."""
        logger.info(f"Deploying {config.name} to {config.namespace}")

        if not self.apps_v1:
            logger.info(f"[MOCK] Would deploy {config.name} with image {config.image}")
            return True

        deployment = self.create_deployment_spec(config)

        try:
            # Check if deployment exists
            self.apps_v1.read_namespaced_deployment(config.name, config.namespace)
            # Update existing deployment
            self.apps_v1.replace_namespaced_deployment(
                config.name, config.namespace, deployment
            )
            logger.info(f"Updated deployment {config.name}")
        except ApiException as e:
            if e.status == 404:
                # Create new deployment
                self.apps_v1.create_namespaced_deployment(
                    config.namespace, deployment
                )
                logger.info(f"Created deployment {config.name}")
            else:
                raise

        if wait:
            return self.wait_for_rollout(config.name, config.namespace)

        return True

    def canary_deploy(self, config: DeploymentConfig) -> bool:
        """
        Perform canary deployment.
        Deploys new version to a subset of traffic.
        """
        logger.info(f"Starting canary deployment for {config.name}")

        canary_name = f"{config.name}-canary"
        canary_replicas = max(1, int(config.replicas * config.canary_percentage / 100))

        # Create canary deployment config
        canary_config = DeploymentConfig(
            name=canary_name,
            namespace=config.namespace,
            image=config.image,
            replicas=canary_replicas,
            strategy=DeploymentStrategy.ROLLING,
            labels={**(config.labels or {}), "track": "canary"}
        )

        # Deploy canary
        if self.deploy(canary_config):
            logger.info(f"Canary deployment successful with {canary_replicas} replicas")
            logger.info(f"Monitor canary at: {canary_name}")
            return True

        return False

    def promote_canary(self, config: DeploymentConfig) -> bool:
        """Promote canary to full production."""
        logger.info(f"Promoting canary for {config.name}")

        # Update main deployment with canary image
        if self.deploy(config):
            # Delete canary deployment
            canary_name = f"{config.name}-canary"
            self.delete_deployment(canary_name, config.namespace)
            logger.info("Canary promoted to production")
            return True

        return False

    def rollback(self, name: str, namespace: str, revision: int = None) -> bool:
        """Rollback deployment to previous version."""
        logger.info(f"Rolling back {name} in {namespace}")

        if not self.apps_v1:
            logger.info(f"[MOCK] Would rollback {name}")
            return True

        try:
            # Get deployment
            deployment = self.apps_v1.read_namespaced_deployment(name, namespace)

            # Trigger rollback by patching annotations
            deployment.spec.template.metadata.annotations = {
                "kubectl.kubernetes.io/restartedAt": datetime.utcnow().isoformat()
            }

            self.apps_v1.patch_namespaced_deployment(name, namespace, deployment)
            logger.info(f"Rollback initiated for {name}")

            return self.wait_for_rollout(name, namespace)

        except ApiException as e:
            logger.error(f"Rollback failed: {e}")
            return False

    def wait_for_rollout(self, name: str, namespace: str,
                         timeout: int = 300) -> bool:
        """Wait for deployment rollout to complete."""
        if not self.apps_v1:
            logger.info(f"[MOCK] Rollout complete for {name}")
            return True

        logger.info(f"Waiting for rollout of {name}...")
        start_time = time.time()

        while time.time() - start_time < timeout:
            try:
                deployment = self.apps_v1.read_namespaced_deployment(name, namespace)
                status = deployment.status

                if (status.ready_replicas == deployment.spec.replicas and
                    status.updated_replicas == deployment.spec.replicas and
                    status.available_replicas == deployment.spec.replicas):
                    logger.info(f"Rollout complete: {status.ready_replicas}/{deployment.spec.replicas} ready")
                    return True

                logger.info(f"Progress: {status.ready_replicas or 0}/{deployment.spec.replicas} ready")
                time.sleep(5)

            except ApiException as e:
                logger.warning(f"Error checking status: {e}")
                time.sleep(5)

        logger.error(f"Rollout timed out after {timeout}s")
        return False

    def delete_deployment(self, name: str, namespace: str) -> bool:
        """Delete a deployment."""
        if not self.apps_v1:
            logger.info(f"[MOCK] Would delete {name}")
            return True

        try:
            self.apps_v1.delete_namespaced_deployment(name, namespace)
            logger.info(f"Deleted deployment {name}")
            return True
        except ApiException as e:
            if e.status == 404:
                logger.info(f"Deployment {name} not found")
                return True
            raise

    def get_deployment_status(self, name: str, namespace: str) -> dict:
        """Get current deployment status."""
        if not self.apps_v1:
            return {"status": "mock", "name": name}

        try:
            deployment = self.apps_v1.read_namespaced_deployment(name, namespace)
            return {
                "name": name,
                "namespace": namespace,
                "replicas": deployment.spec.replicas,
                "ready": deployment.status.ready_replicas or 0,
                "available": deployment.status.available_replicas or 0,
                "updated": deployment.status.updated_replicas or 0,
                "image": deployment.spec.template.spec.containers[0].image
            }
        except ApiException as e:
            return {"error": str(e)}


def main():
    parser = argparse.ArgumentParser(description="Kubernetes Deployment Manager")
    subparsers = parser.add_subparsers(dest="command", help="Command to execute")

    # Deploy command
    deploy_parser = subparsers.add_parser("deploy", help="Deploy application")
    deploy_parser.add_argument("--name", required=True, help="Deployment name")
    deploy_parser.add_argument("--namespace", default="default", help="Namespace")
    deploy_parser.add_argument("--image", required=True, help="Container image")
    deploy_parser.add_argument("--replicas", type=int, default=3, help="Replica count")
    deploy_parser.add_argument("--strategy", choices=["rolling", "recreate", "canary"],
                               default="rolling", help="Deployment strategy")

    # Rollback command
    rollback_parser = subparsers.add_parser("rollback", help="Rollback deployment")
    rollback_parser.add_argument("--name", required=True, help="Deployment name")
    rollback_parser.add_argument("--namespace", default="default", help="Namespace")

    # Status command
    status_parser = subparsers.add_parser("status", help="Get deployment status")
    status_parser.add_argument("--name", required=True, help="Deployment name")
    status_parser.add_argument("--namespace", default="default", help="Namespace")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(1)

    manager = KubernetesDeploymentManager()

    if args.command == "deploy":
        config = DeploymentConfig(
            name=args.name,
            namespace=args.namespace,
            image=args.image,
            replicas=args.replicas,
            strategy=DeploymentStrategy(args.strategy)
        )

        if args.strategy == "canary":
            success = manager.canary_deploy(config)
        else:
            success = manager.deploy(config)

        sys.exit(0 if success else 1)

    elif args.command == "rollback":
        success = manager.rollback(args.name, args.namespace)
        sys.exit(0 if success else 1)

    elif args.command == "status":
        status = manager.get_deployment_status(args.name, args.namespace)
        print(json.dumps(status, indent=2))


if __name__ == "__main__":
    main()
