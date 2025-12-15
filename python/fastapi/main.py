"""
FastAPI Application - DevOps Metrics API
Demonstrates: REST API, async operations, health checks, Prometheus metrics
"""
from fastapi import FastAPI, HTTPException, Depends, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
import asyncio
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="DevOps Metrics API",
    description="API for collecting and exposing infrastructure metrics",
    version="1.0.0"
)

# CORS middleware for cross-origin requests
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Pydantic Models
class MetricInput(BaseModel):
    name: str = Field(..., description="Metric name")
    value: float = Field(..., description="Metric value")
    labels: Optional[dict] = Field(default={}, description="Metric labels")
    timestamp: Optional[datetime] = Field(default_factory=datetime.utcnow)


class DeploymentStatus(BaseModel):
    environment: str
    version: str
    status: str
    replicas: int
    healthy_replicas: int


class HealthResponse(BaseModel):
    status: str
    timestamp: datetime
    version: str
    dependencies: dict


# In-memory storage (use Redis/PostgreSQL in production)
metrics_store: List[dict] = []
deployment_cache: dict = {}


# Health check endpoint for Kubernetes liveness/readiness probes
@app.get("/health", response_model=HealthResponse, tags=["Health"])
async def health_check():
    """
    Health check endpoint for container orchestration.
    Used by Kubernetes liveness and readiness probes.
    """
    return HealthResponse(
        status="healthy",
        timestamp=datetime.utcnow(),
        version="1.0.0",
        dependencies={
            "database": "connected",
            "cache": "connected",
            "message_queue": "connected"
        }
    )


@app.get("/ready", tags=["Health"])
async def readiness_check():
    """Readiness probe - checks if app is ready to receive traffic."""
    # Add actual dependency checks here
    return {"ready": True}


# Metrics endpoints
@app.post("/metrics", tags=["Metrics"])
async def ingest_metric(metric: MetricInput, background_tasks: BackgroundTasks):
    """
    Ingest infrastructure metrics.
    Supports async processing for high-throughput scenarios.
    """
    metric_data = metric.model_dump()
    metrics_store.append(metric_data)

    # Process metric asynchronously
    background_tasks.add_task(process_metric_async, metric_data)

    logger.info(f"Metric ingested: {metric.name}={metric.value}")
    return {"status": "accepted", "metric_id": len(metrics_store)}


@app.get("/metrics", tags=["Metrics"])
async def get_metrics(
    name: Optional[str] = None,
    limit: int = 100
):
    """Retrieve stored metrics with optional filtering."""
    results = metrics_store
    if name:
        results = [m for m in results if m["name"] == name]
    return {"metrics": results[-limit:], "total": len(results)}


@app.get("/metrics/prometheus", tags=["Metrics"])
async def prometheus_metrics():
    """
    Expose metrics in Prometheus format.
    Compatible with Prometheus scraping.
    """
    output = []
    for metric in metrics_store[-1000:]:
        labels = ",".join([f'{k}="{v}"' for k, v in metric.get("labels", {}).items()])
        if labels:
            output.append(f'{metric["name"]}{{{labels}}} {metric["value"]}')
        else:
            output.append(f'{metric["name"]} {metric["value"]}')
    return "\n".join(output)


# Deployment tracking
@app.post("/deployments/{environment}", tags=["Deployments"])
async def register_deployment(environment: str, deployment: DeploymentStatus):
    """Register a new deployment for tracking."""
    deployment_cache[environment] = deployment.model_dump()
    logger.info(f"Deployment registered: {environment} v{deployment.version}")
    return {"status": "registered", "environment": environment}


@app.get("/deployments", tags=["Deployments"])
async def get_deployments():
    """Get all tracked deployments."""
    return {"deployments": deployment_cache}


@app.get("/deployments/{environment}", tags=["Deployments"])
async def get_deployment(environment: str):
    """Get deployment status for specific environment."""
    if environment not in deployment_cache:
        raise HTTPException(status_code=404, detail="Environment not found")
    return deployment_cache[environment]


# Background task for async metric processing
async def process_metric_async(metric: dict):
    """Process metric asynchronously - simulate alerting logic."""
    await asyncio.sleep(0.1)  # Simulate processing

    # Example: Alert on high values
    if metric["value"] > 90:
        logger.warning(f"High value alert: {metric['name']}={metric['value']}")


# Startup and shutdown events
@app.on_event("startup")
async def startup_event():
    """Initialize connections on startup."""
    logger.info("Starting DevOps Metrics API...")
    # Initialize database connections, cache, etc.


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown."""
    logger.info("Shutting down DevOps Metrics API...")
    # Close connections gracefully


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
