"""
Performance Test Endpoint
Populates the registry with 500 models for load testing.
"""

import logging
from fastapi import APIRouter, Header, HTTPException
from ..models import ArtifactType
from ..services import ingestion_service

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/performance_test", status_code=201)
async def setup_performance_test(
    x_authorization: str = Header(None, alias="X-Authorization"),
):
    """
    Setup the registry for performance testing.
    1. Downloads 'Tiny-LLM' (real ingestion).
    2. Creates 499 dummy artifact entries with small text files.
    """
    # Authentication check (placeholder)
    if not x_authorization:
        logger.warning("Missing X-Authorization header for performance test setup")

    target_url = "https://huggingface.co/arnir0/Tiny-LLM"
    base_name = "Tiny-LLM"
    
    try:
        # 1. Ingest the real base model
        logger.info(f"Setting up performance test with model: {target_url}")
        
        try:
            # Use the full ingestion flow for the first one
            # This ensures we have at least one real, fully rated model
            # Note: This might fail if it already exists, which is fine, we catch 409
            await ingestion_service.ingest_artifact(
                url=target_url,
                artifact_type=ArtifactType.model,
                name_override=base_name
            )
            logger.info("Base model created successfully.")
        except HTTPException as e:
            if e.status_code == 409:
                logger.info("Base model already exists.")
            else:
                raise e
            
        # 2. Create 499 dummy artifacts
        logger.info("Creating 499 dummy artifacts...")
        
        created_count = 0
        
        for i in range(1, 500):
            dummy_name = f"{base_name}-dummy-{i}"
            
            # Use the simplified dummy ingestion
            await ingestion_service.ingest_dummy_artifact(
                url=target_url, # Keep same URL for reference
                name=dummy_name,
                version="v1"
            )
            created_count += 1
            
            if i % 50 == 0:
                logger.info(f"Created {i} dummy artifacts...")
            
        logger.info(f"Performance test setup complete. Created {created_count} new dummy artifacts.")
        return {"message": f"Performance test setup complete. New Dummies: {created_count}"}

    except Exception as e:
        logger.error(f"Performance test setup failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/performance_test/execute", status_code=200)
async def execute_performance_test(
    clients: int = 100,
    iterations: int = 5,
    url: str = "http://localhost:8000",
    x_authorization: str = Header(None, alias="X-Authorization"),
):
    """
    Trigger the performance test workload from the server.
    Runs the client script logic internally.
    """
    from ..performance_test_client import run_load_test
    import requests
    import statistics
    import time

    # Authentication check (placeholder)
    if not x_authorization:
        logger.warning("Missing X-Authorization header for performance test execution")

    logger.info(f"Starting performance test execution: clients={clients}, iterations={iterations}, url={url}")

    try:
        # 1. Discover Artifacts (Tiny-LLM)
        headers = {"X-Authorization": x_authorization or "test-token"}
        query = [{"name": "Tiny-LLM"}]
        
        # We can call the service directly or use requests. 
        # Using requests simulates a real external client better, even if running on localhost.
        response = requests.post(f"{url}/artifacts", json=query, headers=headers)
        
        if response.status_code != 200:
            raise HTTPException(status_code=500, detail=f"Failed to list artifacts: {response.text}")
            
        artifacts = response.json()
        if not artifacts:
            raise HTTPException(status_code=404, detail="Tiny-LLM artifact not found. Run setup first.")
            
        target_artifact_id = artifacts[0]["id"]
        artifact_ids = [target_artifact_id]
        
        # 2. Run Iterations
        all_metrics = []
        
        for i in range(iterations):
            logger.info(f"Iteration {i+1}/{iterations}...")
            metrics = run_load_test(url, clients, artifact_ids, headers)
            all_metrics.append(metrics)
            # Small delay
            time.sleep(1)
            
        # 3. Average Results
        avg_throughput = statistics.mean([m["throughput"] for m in all_metrics])
        avg_mean_latency = statistics.mean([m["mean_latency"] for m in all_metrics])
        avg_median_latency = statistics.mean([m["median_latency"] for m in all_metrics])
        avg_p99_latency = statistics.mean([m["p99_latency"] for m in all_metrics])
        
        results = {
            "config": {
                "clients": clients,
                "iterations": iterations,
                "url": url
            },
            "results": {
                "throughput_req_per_sec": avg_throughput,
                "mean_latency_sec": avg_mean_latency,
                "median_latency_sec": avg_median_latency,
                "p99_latency_sec": avg_p99_latency
            },
            "raw_metrics": all_metrics
        }
        
        logger.info(f"Performance test completed: {results['results']}")
        return results

    except Exception as e:
        logger.error(f"Performance test execution failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
