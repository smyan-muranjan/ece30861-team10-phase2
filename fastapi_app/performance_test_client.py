import argparse
import concurrent.futures
import time
import requests
import statistics
import sys
import json
import logging

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def get_artifact_metadata(base_url, artifact_id, headers):
    """Get metadata for an artifact."""
    url = f"{base_url}/artifacts/model/{artifact_id}"
    start_time = time.time()
    response = requests.get(url, headers=headers)
    latency = time.time() - start_time
    
    if response.status_code != 200:
        logger.error(f"Failed to get metadata for {artifact_id}: {response.status_code}")
        return None, latency
        
    return response.json(), latency

def download_artifact(download_url, headers):
    """Download the artifact content."""
    start_time = time.time()
    
    # Handle local file paths (for local testing)
    if not download_url.startswith("http"):
        try:
            # Remove file:// prefix if present
            if download_url.startswith("file://"):
                file_path = download_url[7:]
            else:
                file_path = download_url
                
            with open(file_path, "rb") as f:
                # Read file to simulate download
                while f.read(8192):
                    pass
            latency = time.time() - start_time
            return True, latency
        except Exception as e:
            logger.error(f"Failed to read local file {download_url}: {e}")
            return False, time.time() - start_time

    response = requests.get(download_url, headers=headers, stream=True)
    
    # Consume content to ensure download is complete
    size = 0
    if response.status_code == 200:
        for chunk in response.iter_content(chunk_size=8192):
            size += len(chunk)
    else:
        logger.error(f"Failed to download from {download_url}: {response.status_code}")
        return False, time.time() - start_time
        
    latency = time.time() - start_time
    return True, latency

def simulate_client(client_id, base_url, artifact_ids, headers):
    """Simulate a single client downloading an artifact."""
    # Pick an artifact ID (round robin or random)
    artifact_id = artifact_ids[client_id % len(artifact_ids)]
    
    logger.debug(f"Client {client_id} starting download for artifact {artifact_id}")
    
    # 1. Get Metadata
    metadata, meta_latency = get_artifact_metadata(base_url, artifact_id, headers)
    
    if not metadata:
        return {"success": False, "error": "metadata_failed"}
        
    download_url = metadata.get("data", {}).get("download_url")
    if not download_url:
        # If running locally/docker, the download URL might need adjustment if it's localhost
        # But let's assume it's correct for now or relative
        logger.error(f"No download URL for artifact {artifact_id}")
        return {"success": False, "error": "no_download_url"}
        
    # Fix localhost URL if needed (e.g. if running script outside container but app inside)
    # For this task, we assume script runs in same network context or URL is accessible
    
    # 2. Download Artifact
    success, download_latency = download_artifact(download_url, headers)
    
    total_latency = meta_latency + download_latency
    
    return {
        "success": success,
        "client_id": client_id,
        "artifact_id": artifact_id,
        "meta_latency": meta_latency,
        "download_latency": download_latency,
        "total_latency": total_latency
    }

def run_load_test(base_url, clients, artifact_ids, headers):
    """Run a single iteration of the load test."""
    logger.info(f"Starting load test iteration with {clients} clients...")
    
    start_time = time.time()
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=clients) as executor:
        futures = [
            executor.submit(simulate_client, i, base_url, artifact_ids, headers)
            for i in range(clients)
        ]
        
        results = []
        for future in concurrent.futures.as_completed(futures):
            results.append(future.result())
            
    total_duration = time.time() - start_time
    
    successful_requests = [r for r in results if r["success"]]
    failed_requests = [r for r in results if not r["success"]]
    
    metrics = {
        "total_requests": clients,
        "successful": len(successful_requests),
        "failed": len(failed_requests),
        "duration": total_duration,
        "throughput": len(successful_requests) / total_duration if total_duration > 0 else 0,
        "mean_latency": 0,
        "median_latency": 0,
        "p99_latency": 0
    }
    
    if successful_requests:
        latencies = [r["total_latency"] for r in successful_requests]
        metrics["mean_latency"] = statistics.mean(latencies)
        metrics["median_latency"] = statistics.median(latencies)
        # Handle small sample sizes for quantiles
        if len(latencies) >= 100:
            metrics["p99_latency"] = statistics.quantiles(latencies, n=100)[98]
        else:
            metrics["p99_latency"] = max(latencies)
            
    return metrics

def main():
    parser = argparse.ArgumentParser(description="Performance Test Client")
    parser.add_argument("--url", default="http://localhost:8000", help="Base URL of the API")
    parser.add_argument("--clients", type=int, default=100, help="Number of concurrent clients")
    parser.add_argument("--setup", action="store_true", help="Run setup first")
    parser.add_argument("--iterations", type=int, default=5, help="Number of test iterations to average")
    args = parser.parse_args()
    
    base_url = args.url
    headers = {"X-Authorization": "test-token"} # Placeholder token
    
    # 1. Setup (Optional)
    if args.setup:
        logger.info("Running setup...")
        response = requests.post(f"{base_url}/performance_test", headers=headers)
        if response.status_code == 201:
            logger.info("Setup complete: " + json.dumps(response.json()))
        else:
            logger.error(f"Setup failed: {response.text}")
            sys.exit(1)
            
    # 2. Discover Artifacts
    logger.info("Fetching artifact list...")
    # Search specifically for Tiny-LLM
    query = [{"name": "Tiny-LLM"}]
    response = requests.post(f"{base_url}/artifacts", json=query, headers=headers)
    
    if response.status_code != 200:
        logger.error(f"Failed to list artifacts: {response.text}")
        sys.exit(1)
        
    artifacts = response.json()
    if not artifacts:
        logger.error("Tiny-LLM artifact not found. Did you run --setup?")
        sys.exit(1)
        
    # Use only the first matching artifact (should be unique or we pick one)
    target_artifact_id = artifacts[0]["id"]
    artifact_ids = [target_artifact_id]
    logger.info(f"Targeting artifact: {artifacts[0]['name']} (ID: {target_artifact_id})")

    # 3. Run Load Test Iterations
    all_metrics = []
    
    print(f"\nRunning {args.iterations} iterations with {args.clients} clients each...")
    
    for i in range(args.iterations):
        print(f"Iteration {i+1}/{args.iterations}...", end=" ", flush=True)
        metrics = run_load_test(base_url, args.clients, artifact_ids, headers)
        all_metrics.append(metrics)
        print(f"Done. Throughput: {metrics['throughput']:.2f} req/s")
        # Small delay between iterations to let system settle
        time.sleep(1)
        
    # 4. Average Results
    avg_throughput = statistics.mean([m["throughput"] for m in all_metrics])
    avg_mean_latency = statistics.mean([m["mean_latency"] for m in all_metrics])
    avg_median_latency = statistics.mean([m["median_latency"] for m in all_metrics])
    avg_p99_latency = statistics.mean([m["p99_latency"] for m in all_metrics])
    
    print("\n=== Average Performance Results ===")
    print(f"Iterations: {args.iterations}")
    print(f"Clients per Iteration: {args.clients}")
    print(f"Avg Throughput: {avg_throughput:.2f} req/s")
    print(f"Avg Mean Latency: {avg_mean_latency:.4f} s")
    print(f"Avg Median Latency: {avg_median_latency:.4f} s")
    print(f"Avg 99th Percentile Latency: {avg_p99_latency:.4f} s")
    print("===================================\n")

if __name__ == "__main__":
    main()
