#!/usr/bin/env python3
"""
Test the GET /artifacts/{artifact_type}/{id} endpoint
"""
import httpx
import sys
from database import get_db

BASE_URL = "http://localhost:8000"

def test_retrieve_artifact():
    """Test retrieving an artifact by ID"""
    print("=" * 60)
    print("Testing GET /artifacts/{artifact_type}/{id} endpoint")
    print("=" * 60)
    
    # First, check if we have any artifacts in the database
    print("\n1. Checking database for existing artifacts...")
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, type, url, zip_key FROM artifacts LIMIT 5")
        artifacts = cursor.fetchall()
    
    if not artifacts:
        print("❌ No artifacts found in database. Please run test_upload.py first to create test data.")
        return False
    
    print(f"✅ Found {len(artifacts)} artifact(s) in database:")
    for artifact_id, name, artifact_type, url, zip_key in artifacts:
        print(f"   - ID {artifact_id}: {name} (type={artifact_type}, has_zip={zip_key is not None})")
    
    # Test with the first artifact
    test_id, test_name, test_type, test_url, test_zip = artifacts[0]
    
    print(f"\n2. Testing retrieve for artifact ID {test_id} (type={test_type})...")
    
    try:
        response = httpx.get(
            f"{BASE_URL}/artifacts/{test_type}/{test_id}",
            headers={
                "X-Authorization": "test-token"
            },
            timeout=10.0
        )
        
        print(f"   Status Code: {response.status_code}")
        
        if response.status_code == 200:
            data = response.json()
            print(f"   ✅ SUCCESS - Retrieved artifact:")
            print(f"      Name: {data['metadata']['name']}")
            print(f"      ID: {data['metadata']['id']}")
            print(f"      Type: {data['metadata']['type']}")
            print(f"      URL: {data['data']['url']}")
            
            if 'download_url' in data['data'] and data['data']['download_url']:
                print(f"      Download URL: {data['data']['download_url'][:100]}...")
                print(f"      ✅ Presigned URL generated successfully")
            else:
                print(f"      ⚠️  No download_url (ZIP may still be processing)")
            
            return True
        else:
            print(f"   ❌ FAILED - Status {response.status_code}")
            print(f"   Response: {response.text}")
            return False
            
    except Exception as e:
        print(f"   ❌ ERROR: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_retrieve_not_found():
    """Test retrieving a non-existent artifact"""
    print("\n" + "=" * 60)
    print("Testing 404 - Artifact Not Found")
    print("=" * 60)
    
    print("\n3. Testing with non-existent artifact ID 99999...")
    
    try:
        response = httpx.get(
            f"{BASE_URL}/artifacts/model/99999",
            headers={"X-Authorization": "test-token"},
            timeout=10.0
        )
        
        print(f"   Status Code: {response.status_code}")
        
        if response.status_code == 404:
            print(f"   ✅ SUCCESS - Correctly returned 404")
            print(f"   Response: {response.json()}")
            return True
        else:
            print(f"   ❌ FAILED - Expected 404, got {response.status_code}")
            return False
            
    except Exception as e:
        print(f"   ❌ ERROR: {e}")
        return False


def test_retrieve_type_mismatch():
    """Test retrieving an artifact with wrong type"""
    print("\n" + "=" * 60)
    print("Testing 404 - Artifact Type Mismatch")
    print("=" * 60)
    
    # Get first artifact
    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id, type FROM artifacts LIMIT 1")
        row = cursor.fetchone()
    
    if not row:
        print("   ⚠️  No artifacts to test with")
        return True
    
    artifact_id, correct_type = row
    wrong_type = "dataset" if correct_type != "dataset" else "model"
    
    print(f"\n4. Testing artifact {artifact_id} with wrong type (correct={correct_type}, using={wrong_type})...")
    
    try:
        response = httpx.get(
            f"{BASE_URL}/artifacts/{wrong_type}/{artifact_id}",
            headers={"X-Authorization": "test-token"},
            timeout=10.0
        )
        
        print(f"   Status Code: {response.status_code}")
        
        if response.status_code == 404:
            print(f"   ✅ SUCCESS - Correctly returned 404 for type mismatch")
            return True
        else:
            print(f"   ❌ FAILED - Expected 404, got {response.status_code}")
            return False
            
    except Exception as e:
        print(f"   ❌ ERROR: {e}")
        return False


if __name__ == "__main__":
    print("\n🔍 FastAPI Retrieve Endpoint Test")
    print("Make sure the server is running: ./dev_run.sh\n")
    
    # Run all tests
    results = []
    results.append(test_retrieve_artifact())
    results.append(test_retrieve_not_found())
    results.append(test_retrieve_type_mismatch())
    
    # Summary
    print("\n" + "=" * 60)
    print("TEST SUMMARY")
    print("=" * 60)
    passed = sum(results)
    total = len(results)
    print(f"Passed: {passed}/{total}")
    
    if passed == total:
        print("✅ All tests passed!")
        sys.exit(0)
    else:
        print("❌ Some tests failed")
        sys.exit(1)
