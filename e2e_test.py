import json
import os
import sys

import boto3
import requests

# ---  CONFIGURE THESE VALUES VIA ENVIRONMENT VARIABLES  ---
API_ENDPOINT = os.environ.get("E2E_API_ENDPOINT")
S3_BUCKET = os.environ.get("E2E_S3_BUCKET")
AUTH_TOKEN = os.environ.get("E2E_AUTH_TOKEN")
# --- End Configuration ---

# Global session and clients
session = requests.Session()

# Set the authentication token for all requests in this session
if AUTH_TOKEN:
    session.headers.update({"X-Authorization": AUTH_TOKEN})
else:
    print(
        "Warning: E2E_AUTH_TOKEN is not set. Requests will likely fail.",
        file=sys.stderr,
    )

s3_client = boto3.client("s3")

# This will store the ID of the model we create
created_model_id = None


def run_test(test_function, *args):
    """Helper to run a test step and print results."""
    print(f"--- Running: {test_function.__name__} ---")
    try:
        test_function(*args)
        print(f"PASSED: {test_function.__name__}\n")
        return True
    except Exception as e:
        print(f"FAILED: {test_function.__name__}")
        print(f"   Error: {e}\n")
        # Exit on first failure to stop cascading errors
        sys.exit(1)


def test_upload_model_success():
    """
    Tests POST /artifact/model
    - Expects 201 Created
    - Verifies S3 upload
    - Saves the new model ID
    """
    global created_model_id

    url = f"{API_ENDPOINT}/artifact/model"
    payload = {"url": "https://huggingface.co/google-bert/bert-base-uncased"}

    print(f"Sending POST to {url} with URL: {payload['url']}")
    response = session.post(url, data=json.dumps(payload), timeout=300)

    if response.status_code != 201:
        print(f"   Response Body: {response.text}")
        raise Exception(
            f"Expected status code 201, got {response.status_code}")

    data = response.json()
    print(f"   Success. Response: {json.dumps(data, indent=2)}")

    # 1. Check response structure
    assert "metadata" in data, "Response missing 'metadata'"
    assert "id" in data["metadata"], "Metadata missing 'id'"
    assert "name" in data["metadata"], "Metadata missing 'name'"
    assert data["metadata"]["type"] == "model"

    created_model_id = data["metadata"]["id"]
    name = data["metadata"]["name"]
    version = data["metadata"]["version"]

    # 2. Verify S3 side-effect
    expected_s3_key = f"model/{name}/{version}/artifact_bundle.zip"
    print(f"   Verifying S3 object: s3://{S3_BUCKET}/{expected_s3_key}")
    try:
        s3_client.head_object(Bucket=S3_BUCKET, Key=expected_s3_key)
        print("   S3 object verified.")
    except s3_client.exceptions.ClientError as e:
        if e.response["Error"]["Code"] == "404":
            raise Exception(f"S3 object not found at {expected_s3_key}")
        else:
            raise Exception(f"S3 verification failed: {e}")


def test_rate_model_success():
    """
    Tests GET /artifact/model/{id}/rate
    - Depends on test_upload_model_success
    - Expects 200 OK
    - Verifies ModelRating schema
    """
    if not created_model_id:
        raise Exception(
            "Skipping test: No model ID was created by the upload test.")

    url = f"{API_ENDPOINT}/artifact/model/{created_model_id}/rate"

    print(f"Sending GET to {url}")
    response = session.get(url, timeout=60)

    if response.status_code != 200:
        print(f"   Response Body: {response.text}")
        raise Exception(
            f"Expected status code 200, got {response.status_code}")

    data = response.json()
    print(f"   Success. Response keys: {list(data.keys())}")

    # 1. Check schema
    required_keys = [
        "name",
        "category",
        "net_score",
        "net_score_latency",
        "ramp_up_time",
        "bus_factor",
        "performance_claims",
        "license",
        "dataset_and_code_score",
        "dataset_quality",
        "code_quality",
        "reproducibility",
        "reviewedness",
        "tree_score",
        "size_score",
    ]
    for key in required_keys:
        assert key in data, f"Response missing required key: '{key}'"

    # 2. Check specific values
    assert data["category"] == "MODEL"
    assert isinstance(data["net_score"], float)
    assert isinstance(data["size_score"], dict)
    assert "desktop_pc" in data["size_score"]
    print(f"   NetScore: {data['net_score']:.2f}")


def test_upload_duplicate_fails():
    """
    Tests POST /artifact/model (Duplicate)
    - Expects 409 Conflict
    """
    if not created_model_id:
        raise Exception(
            "Skipping test: No model ID was created to test duplication.")

    url = f"{API_ENDPOINT}/artifact/model"
    payload = {"url": "https://huggingface.co/google-bert/bert-base-uncased"}

    print(f"Sending duplicate POST to {url}")
    response = session.post(url, data=json.dumps(payload), timeout=300)

    if response.status_code != 409:
        print(f"   Response Body: {response.text}")
        raise Exception(
            f"Expected status code 409, got {response.status_code}")

    print(f"   Got expected 409 Conflict: {response.json().get('error')}")


def test_rate_non_existent_fails():
    """
    Tests GET /artifact/model/{id}/rate (Bad ID)
    - Expects 404 Not Found
    """
    non_existent_id = "999999999"
    url = f"{API_ENDPOINT}/artifact/model/{non_existent_id}/rate"

    print(f"Sending GET to {url}")
    response = session.get(url, timeout=60)

    if response.status_code != 404:
        print(f"   Response Body: {response.text}")
        raise Exception(
            f"Expected status code 404, got {response.status_code}")

    print(f"   Got expected 404 Not Found: {response.json().get('error')}")


def main():
    """Runs the end-to-end test suite."""

    # --- Environment Variable Validation ---
    if not API_ENDPOINT:
        print("FAILED: E2E_API_ENDPOINT environment variable not set.", file=sys.stderr)
        print("   Please set it like: $env:E2E_API_ENDPOINT='https://...'")
        sys.exit(1)
    if not S3_BUCKET:
        print("FAILED: E2E_S3_BUCKET environment variable not set.", file=sys.stderr)
        print("   Please set it like: $env:E2E_S3_BUCKET='your-bucket-name'")
        sys.exit(1)
    if not AUTH_TOKEN:
        print("FAILED: E2E_AUTH_TOKEN environment variable not set.", file=sys.stderr)
        print("   This is required by your API. Run get_auth_token.ps1 first.")
        sys.exit(1)
    # --- End Validation ---

    print(f"Testing API: {API_ENDPOINT}")
    print(f"Using S3 Bucket: {S3_BUCKET}")
    print(f"Using Auth Token: {AUTH_TOKEN[:10]}...\n")  # Show partial token

    # Run tests in order
    run_test(test_upload_model_success)
    run_test(test_rate_model_success)
    run_test(test_upload_duplicate_fails)
    run_test(test_rate_non_existent_fails)

    print("🎉 All tests passed!")


if __name__ == "__main__":
    main()
