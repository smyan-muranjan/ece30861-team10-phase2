"""
Test the migrated POST /artifact/{type} endpoint
"""
import httpx
import json


def test_artifact_upload():
    """Test artifact upload endpoint"""
    base_url = "http://localhost:8000"
    
    print("=" * 60)
    print("Testing POST /artifact/model endpoint")
    print("=" * 60)
    print()
    
    # Test data - use a small GitHub repo for testing
    test_url = "https://github.com/octocat/Hello-World"
    
    payload = {
        "url": test_url
    }
    
    headers = {
        "Content-Type": "application/json",
        "X-Authorization": "bearer test-token"
    }
    
    print(f"📤 Sending POST request to /artifact/model")
    print(f"   URL: {test_url}")
    print()
    
    try:
        with httpx.Client(base_url=base_url, timeout=30.0) as client:
            response = client.post(
                "/artifact/model",
                json=payload,
                headers=headers
            )
            
            print(f"Status Code: {response.status_code}")
            print()
            
            if response.status_code < 500:
                try:
                    data = response.json()
                    print("Response:")
                    print(json.dumps(data, indent=2))
                except:
                    print("Response:")
                    print(response.text)
            else:
                print(f"Error: {response.text}")
            
            print()
            print("=" * 60)
            
            if response.status_code == 201:
                print("✅ Success! Artifact created")
            elif response.status_code == 424:
                print("⚠️  Rating below threshold (expected for some repos)")
            elif response.status_code == 409:
                print("⚠️  Artifact already exists")
            else:
                print(f"❌ Unexpected status code: {response.status_code}")
                
    except httpx.ConnectError:
        print("❌ Connection failed. Is the server running?")
        print("   Run: cd fastapi_app && ./dev_run.sh")
    except Exception as e:
        print(f"❌ Error: {e}")


if __name__ == "__main__":
    test_artifact_upload()
