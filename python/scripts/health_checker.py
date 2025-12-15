#!/usr/bin/env python3
"""
Infrastructure Health Checker Script
Demonstrates: Async operations, API integration, monitoring patterns
"""
import asyncio
import aiohttp
import argparse
import json
import sys
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import List, Dict, Optional
from enum import Enum
import logging

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class HealthStatus(Enum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"


@dataclass
class ServiceHealth:
    name: str
    url: str
    status: HealthStatus
    response_time_ms: float
    status_code: Optional[int]
    error: Optional[str]
    timestamp: datetime


@dataclass
class HealthReport:
    overall_status: HealthStatus
    services: List[ServiceHealth]
    healthy_count: int
    unhealthy_count: int
    total_count: int
    check_duration_ms: float
    timestamp: datetime


class HealthChecker:
    """
    Asynchronous health checker for distributed services.
    Used in CI/CD pipelines and monitoring systems.
    """

    def __init__(self, timeout: int = 10, max_concurrent: int = 10):
        self.timeout = aiohttp.ClientTimeout(total=timeout)
        self.semaphore = asyncio.Semaphore(max_concurrent)

    async def check_service(self, session: aiohttp.ClientSession,
                            name: str, url: str) -> ServiceHealth:
        """Check health of a single service."""
        start_time = datetime.now()

        async with self.semaphore:
            try:
                async with session.get(url) as response:
                    elapsed = (datetime.now() - start_time).total_seconds() * 1000

                    if response.status == 200:
                        status = HealthStatus.HEALTHY
                    elif response.status < 500:
                        status = HealthStatus.DEGRADED
                    else:
                        status = HealthStatus.UNHEALTHY

                    return ServiceHealth(
                        name=name,
                        url=url,
                        status=status,
                        response_time_ms=elapsed,
                        status_code=response.status,
                        error=None,
                        timestamp=datetime.utcnow()
                    )
            except asyncio.TimeoutError:
                return ServiceHealth(
                    name=name,
                    url=url,
                    status=HealthStatus.UNHEALTHY,
                    response_time_ms=self.timeout.total * 1000,
                    status_code=None,
                    error="Request timed out",
                    timestamp=datetime.utcnow()
                )
            except Exception as e:
                elapsed = (datetime.now() - start_time).total_seconds() * 1000
                return ServiceHealth(
                    name=name,
                    url=url,
                    status=HealthStatus.UNHEALTHY,
                    response_time_ms=elapsed,
                    status_code=None,
                    error=str(e),
                    timestamp=datetime.utcnow()
                )

    async def check_all_services(self, services: Dict[str, str]) -> HealthReport:
        """Check health of all services concurrently."""
        start_time = datetime.now()

        async with aiohttp.ClientSession(timeout=self.timeout) as session:
            tasks = [
                self.check_service(session, name, url)
                for name, url in services.items()
            ]
            results = await asyncio.gather(*tasks)

        elapsed = (datetime.now() - start_time).total_seconds() * 1000

        healthy_count = sum(1 for r in results if r.status == HealthStatus.HEALTHY)
        unhealthy_count = sum(1 for r in results if r.status == HealthStatus.UNHEALTHY)

        # Determine overall status
        if unhealthy_count == 0:
            overall = HealthStatus.HEALTHY
        elif healthy_count > unhealthy_count:
            overall = HealthStatus.DEGRADED
        else:
            overall = HealthStatus.UNHEALTHY

        return HealthReport(
            overall_status=overall,
            services=results,
            healthy_count=healthy_count,
            unhealthy_count=unhealthy_count,
            total_count=len(results),
            check_duration_ms=elapsed,
            timestamp=datetime.utcnow()
        )


def format_report(report: HealthReport, output_format: str = "text") -> str:
    """Format health report for output."""
    if output_format == "json":
        data = {
            "overall_status": report.overall_status.value,
            "healthy_count": report.healthy_count,
            "unhealthy_count": report.unhealthy_count,
            "total_count": report.total_count,
            "check_duration_ms": report.check_duration_ms,
            "timestamp": report.timestamp.isoformat(),
            "services": [
                {
                    "name": s.name,
                    "status": s.status.value,
                    "response_time_ms": s.response_time_ms,
                    "status_code": s.status_code,
                    "error": s.error
                }
                for s in report.services
            ]
        }
        return json.dumps(data, indent=2)

    # Text format
    lines = [
        f"\n{'='*60}",
        f"Health Check Report - {report.timestamp.strftime('%Y-%m-%d %H:%M:%S UTC')}",
        f"{'='*60}",
        f"Overall Status: {report.overall_status.value.upper()}",
        f"Healthy: {report.healthy_count}/{report.total_count}",
        f"Duration: {report.check_duration_ms:.2f}ms",
        f"{'-'*60}"
    ]

    for service in report.services:
        status_icon = {
            HealthStatus.HEALTHY: "[OK]",
            HealthStatus.DEGRADED: "[!!]",
            HealthStatus.UNHEALTHY: "[XX]",
            HealthStatus.UNKNOWN: "[??]"
        }.get(service.status, "[??]")

        line = f"{status_icon} {service.name}: {service.response_time_ms:.2f}ms"
        if service.error:
            line += f" - {service.error}"
        lines.append(line)

    lines.append(f"{'='*60}\n")
    return "\n".join(lines)


async def main():
    parser = argparse.ArgumentParser(description="Check infrastructure health")
    parser.add_argument("--config", "-c", help="Services config file (JSON)")
    parser.add_argument("--output", "-o", choices=["text", "json"], default="text")
    parser.add_argument("--timeout", "-t", type=int, default=10, help="Timeout in seconds")
    parser.add_argument("--fail-on-unhealthy", action="store_true",
                        help="Exit with error code if any service is unhealthy")
    args = parser.parse_args()

    # Default services to check (override with config file)
    services = {
        "api-gateway": "http://localhost:8000/health",
        "auth-service": "http://localhost:8001/health",
        "user-service": "http://localhost:8002/health",
        "notification-service": "http://localhost:8003/health",
    }

    if args.config:
        with open(args.config) as f:
            services = json.load(f)

    checker = HealthChecker(timeout=args.timeout)
    report = await checker.check_all_services(services)

    print(format_report(report, args.output))

    if args.fail_on_unhealthy and report.unhealthy_count > 0:
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
