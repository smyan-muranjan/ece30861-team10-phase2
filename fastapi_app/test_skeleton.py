"""
Simple test script to verify the FastAPI skeleton works
Run this after starting the server with: python test_skeleton.py
"""
import httpx
import json
from typing import Dict, Any


def test_endpoint(client: httpx.Client, method: str, url: str, **kwargs) -> Dict[str, Any]:
    """Test an endpoint and print results"""
    try:
        response = client.request(method, url, **kwargs)
        status = "✅" if response.status_code < 400 else "⚠️" if response.status_code < 500 else "❌"
        print(f"{status} {method} {url} -> {response.status_code}")
        if response.status_code < 500:
            try:
                print(f"   Response: {json.dumps(response.json(), indent=2)[:200]}...")
            except:
                print(f"   Response: {response.text[:200]}")
        return {"status": response.status_code, "success": response.status_code < 400}
    except Exception as e:
        print(f"❌ {method} {url} -> ERROR: {e}")
        return {"status": 0, "success": False, "error": str(e)}


def main():
    """Test the FastAPI skeleton endpoints"""
    print("=" * 60)
    print("Testing FastAPI Trustworthy Model Registry Skeleton")
    print("=" * 60)
    print()
    
    base_url = "http://localhost:8000"
    
    with httpx.Client(base_url=base_url, timeout=10.0) as client:
        results = []
        
        # Test root endpoint
        print("📋 Testing Root Endpoint")
        results.append(test_endpoint(client, "GET", "/"))
        print()
        
        # Test health endpoints
        print("💓 Testing Health Endpoints")
        results.append(test_endpoint(client, "GET", "/health"))
        results.append(test_endpoint(client, "GET", "/health/components"))
        results.append(test_endpoint(client, "GET", "/health/components?windowMinutes=30&includeTimeline=true"))
        print()
        
        # Test tracks endpoint
        print("🏃 Testing Tracks Endpoint")
        results.append(test_endpoint(client, "GET", "/tracks"))
        print()
        
        # Test authentication endpoint (should return 501 for now)
        print("🔐 Testing Authentication Endpoint (should be 501 Not Implemented)")
        results.append(test_endpoint(
            client, 
            "PUT", 
            "/authenticate",
            json={
                "user": {"name": "testuser", "is_admin": False},
                "secret": {"password": "testpass"}
            }
        ))
        print()
        
        # Test artifacts endpoints (should return 501 for now)
        print("📦 Testing Artifacts Endpoints (should be 501 Not Implemented)")
        results.append(test_endpoint(
            client,
            "POST",
            "/artifact/model",
            headers={"X-Authorization": "bearer test"},
            json={"url": "https://huggingface.co/google-bert/bert-base-uncased"}
        ))
        print()
        
        # Test reset endpoint
        print("🔄 Testing Reset Endpoint")
        results.append(test_endpoint(
            client,
            "DELETE",
            "/reset",
            headers={"X-Authorization": "bearer test"}
        ))
        print()
        
        # Summary
        print("=" * 60)
        successful = sum(1 for r in results if r.get("success", False))
        total = len(results)
        print(f"Results: {successful}/{total} endpoints responding correctly")
        print("=" * 60)
        print()
        print("✅ = Success (2xx-3xx)")
        print("⚠️  = Expected error (4xx)")
        print("❌ = Server error (5xx) or connection failed")
        print()
        print("Next steps:")
        print("1. Implement the artifact creation logic")
        print("2. Integrate Phase 1 rating code")
        print("3. Add S3 upload/download")
        print("4. Implement authentication")
        print()


if __name__ == "__main__":
    main()
