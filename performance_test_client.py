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

def main():
    parser = argparse.ArgumentParser(description="Performance Test Client")
    parser.add_argument("--url", default="http://localhost:8000", help="Base URL of the API")
    parser.add_argument("--clients", type=int, default=100, help="Number of concurrent clients")
    parser.add_argument("--setup", action="store_true", help="Run setup first")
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
    # We need to know which IDs to request. We can list them or assume a range.
    # Let's list them to be safe.
    logger.info("Fetching artifact list...")
    # We'll search for all artifacts
    query = [{"name": "*"}]
    response = requests.post(f"{base_url}/artifacts", json=query, headers=headers)
    
    if response.status_code != 200:
        logger.error(f"Failed to list artifacts: {response.text}")
        sys.exit(1)
        
    artifacts = response.json()
    if not artifacts:
        logger.error("No artifacts found. Did you run --setup?")
        sys.exit(1)
        
    artifact_ids = [a["id"] for a in artifacts]
    logger.info(f"Found {len(artifact_ids)} artifacts for testing.")
    
    if len(artifact_ids) < args.clients:
        logger.warning(f"Number of artifacts ({len(artifact_ids)}) is less than clients ({args.clients}). Some will be reused.")

    # 3. Run Load Test
    logger.info(f"Starting load test with {args.clients} clients...")
    
    start_time = time.time()
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.clients) as executor:
        futures = [
            executor.submit(simulate_client, i, base_url, artifact_ids, headers)
            for i in range(args.clients)
        ]
        
        results = []
        for future in concurrent.futures.as_completed(futures):
            results.append(future.result())
            
    total_duration = time.time() - start_time
    
    # 4. Analyze Results
    successful_requests = [r for r in results if r["success"]]
    failed_requests = [r for r in results if not r["success"]]
    
    logger.info(f"Test completed in {total_duration:.2f} seconds")
    logger.info(f"Successful requests: {len(successful_requests)}")
    logger.info(f"Failed requests: {len(failed_requests)}")
    
    if successful_requests:
        latencies = [r["total_latency"] for r in successful_requests]
        mean_latency = statistics.mean(latencies)
        median_latency = statistics.median(latencies)
        p99_latency = statistics.quantiles(latencies, n=100)[98] # 99th percentile
        
        throughput = len(successful_requests) / total_duration
        
        print("\n=== Performance Results ===")
        print(f"Total Requests: {args.clients}")
        print(f"Successful: {len(successful_requests)}")
        print(f"Failed: {len(failed_requests)}")
        print(f"Total Duration: {total_duration:.2f} s")
        print(f"Throughput: {throughput:.2f} req/s")
        print(f"Mean Latency: {mean_latency:.4f} s")
        print(f"Median Latency: {median_latency:.4f} s")
        print(f"99th Percentile Latency: {p99_latency:.4f} s")
        print("===========================\n")
    else:
        logger.error("No successful requests.")

if __name__ == "__main__":
    main()
