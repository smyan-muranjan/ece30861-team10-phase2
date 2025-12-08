import pytest
from unittest.mock import MagicMock
from fastapi_app.models import ArtifactType

# === Regex Search ===
def test_search_by_regex_success(client, override_get_db):
    # Seed DB
    cursor = override_get_db.cursor()
    cursor.execute("INSERT INTO artifacts (name, version, type, url, created_at, updated_at) VALUES ('alpha-model', '1.0', 'model', 'http://a', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    override_get_db.commit()
    
    response = client.post("/artifact/byRegEx", json={"regex": "^alpha.*"})
    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["name"] == "alpha-model"

def test_search_by_regex_no_results(client):
    response = client.post("/artifact/byRegEx", json={"regex": "^zebra.*"})
    assert response.status_code == 404

def test_search_by_regex_invalid(client):
    response = client.post("/artifact/byRegEx", json={"regex": ""})
    assert response.status_code == 400

# === Create Artifact ===
def test_create_artifact_success(client, mock_services):
    payload = {"url": "https://github.com/test/repo"}
    response = client.post("/artifact/model", json=payload)
    assert response.status_code == 201
    assert response.json()["metadata"]["name"] == "test-model"
    mock_services["rate"].assert_called()

def test_create_artifact_dataset_no_rating(client, mock_services):
    mock_services["meta"].return_value = ("dataset", "my-data", "1.0", MagicMock())
    payload = {"url": "https://github.com/test/data"}
    response = client.post("/artifact/dataset", json=payload)
    assert response.status_code == 201
    # Ensure rating was skipped for dataset
    mock_services["rate"].assert_not_called()

def test_create_artifact_exists(client, mock_services, override_get_db):
    # Insert manually
    cursor = override_get_db.cursor()
    cursor.execute("INSERT INTO artifacts (name, version, type, url, created_at, updated_at) VALUES ('test-model', '1.0.0', 'model', 'http://url', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    override_get_db.commit()
    
    payload = {"url": "https://github.com/test/repo"}
    response = client.post("/artifact/model", json=payload)
    assert response.status_code == 409

def test_create_artifact_low_rating(client, mock_services):
    mock_services["rate"].return_value = ({"BusFactor": 0.1}, 0.1, False, {})
    payload = {"url": "https://github.com/bad/repo"}
    response = client.post("/artifact/model", json=payload)
    assert response.status_code == 424

def test_create_artifact_type_mismatch(client, mock_services):
    mock_services["meta"].return_value = ("model", "test-model", "1.0", MagicMock())
    payload = {"url": "https://github.com/test/repo"}
    response = client.post("/artifact/dataset", json=payload)
    assert response.status_code == 400

# === Get Artifact ===
def test_get_artifact_success(client, mock_services, override_get_db):
    # Insert with zip_key
    cursor = override_get_db.cursor()
    cursor.execute("INSERT INTO artifacts (name, version, type, url, zip_key, created_at, updated_at) VALUES ('test-model', '1.0', 'model', 'url', 'key.zip', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    row_id = cursor.lastrowid
    override_get_db.commit()
    
    response = client.get(f"/artifacts/model/{row_id}")
    assert response.status_code == 200
    assert response.json()["data"]["download_url"] is not None

def test_get_artifact_no_zip(client, override_get_db):
    cursor = override_get_db.cursor()
    cursor.execute("INSERT INTO artifacts (name, version, type, url, created_at, updated_at) VALUES ('no-zip', '1.0', 'model', 'url', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    row_id = cursor.lastrowid
    override_get_db.commit()
    
    response = client.get(f"/artifacts/model/{row_id}")
    assert response.status_code == 200
    # Field might be missing or null depending on exclude_none
    data = response.json()["data"]
    assert data.get("download_url") is None

def test_get_artifact_not_found(client):
    response = client.get("/artifacts/model/999")
    assert response.status_code == 404

def test_get_artifact_type_mismatch(client, override_get_db):
    cursor = override_get_db.cursor()
    cursor.execute("INSERT INTO artifacts (name, version, type, url, created_at, updated_at) VALUES ('my-code', '1.0', 'code', 'url', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    row_id = cursor.lastrowid
    override_get_db.commit()
    
    # Requesting 'model' but it's 'code'
    response = client.get(f"/artifacts/model/{row_id}")
    assert response.status_code == 404

# === Update Artifact ===
def test_update_artifact_success(client, mock_services, override_get_db):
    # Insert initial
    cursor = override_get_db.cursor()
    cursor.execute("INSERT INTO artifacts (name, version, type, url, s3_prefix, created_at, updated_at) VALUES ('test-model', '1.0.0', 'model', 'url1', 'prefix', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    row_id = cursor.lastrowid
    override_get_db.commit()
    
    payload = {
        "metadata": {"name": "test-model", "id": row_id, "type": "model"},
        "data": {"url": "https://github.com/test/repo-v2"}
    }
    
    response = client.put(f"/artifacts/model/{row_id}", json=payload)
    assert response.status_code == 200
    mock_services["delete_objects"].assert_called() # Should delete old files
    mock_services["download"].assert_called()       # Should download new

def test_update_artifact_mismatches(client):
    payload = {"metadata": {"name": "diff", "id": 1, "type": "model"}, "data": {"url": "u"}}
    # Path ID vs Payload ID
    response = client.put("/artifacts/model/2", json=payload)
    assert response.status_code == 400
    
# === List Artifacts ===
def test_list_artifacts(client, override_get_db):
    cursor = override_get_db.cursor()
    cursor.execute("INSERT INTO artifacts (name, version, type, url, created_at, updated_at) VALUES ('a', '1', 'model', 'u', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    cursor.execute("INSERT INTO artifacts (name, version, type, url, created_at, updated_at) VALUES ('b', '1', 'dataset', 'u', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    override_get_db.commit()
    
    # Filter by type
    response = client.post("/artifacts", json=[{"name": "*", "types": ["model"]}])
    assert len(response.json()) == 1
    assert response.json()[0]["name"] == "a"
    
    # All
    response = client.post("/artifacts", json=[{"name": "*"}])
    assert len(response.json()) == 2

# === License Check ===
def test_check_license_success(client, mock_services, override_get_db):
    cursor = override_get_db.cursor()
    cursor.execute("INSERT INTO artifacts (name, version, type, url, created_at, updated_at) VALUES ('m', '1', 'model', 'u', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    row_id = cursor.lastrowid
    override_get_db.commit()
    
    response = client.post(f"/artifact/model/{row_id}/license-check", json={"github_url": "https://github.com/a/b"})
    assert response.status_code == 200
    assert response.json() is True

def test_check_license_not_model(client, override_get_db):
    cursor = override_get_db.cursor()
    cursor.execute("INSERT INTO artifacts (name, version, type, url, created_at, updated_at) VALUES ('c', '1', 'code', 'u', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    row_id = cursor.lastrowid
    override_get_db.commit()
    
    response = client.post(f"/artifact/model/{row_id}/license-check", json={"github_url": "https://github.com/a/b"})
    assert response.status_code == 400

# === Rate Model ===
def test_rate_model_success(client, override_get_db):
    # Insert artifact and rating
    cursor = override_get_db.cursor()
    cursor.execute("INSERT INTO artifacts (name, version, type, url, created_at, updated_at) VALUES ('m', '1', 'model', 'u', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    row_id = cursor.lastrowid
    cursor.execute(f"INSERT INTO ratings (artifact_id, name, category, net_score, net_score_latency, ramp_up_time, ramp_up_time_latency, bus_factor, bus_factor_latency, performance_claims, performance_claims_latency, license, license_latency, dataset_and_code_score, dataset_and_code_score_latency, dataset_quality, dataset_quality_latency, code_quality, code_quality_latency, reproducibility, reproducibility_latency, reviewedness, reviewedness_latency, tree_score, tree_score_latency, size_score_latency, computed_at) VALUES ({row_id}, 'm', 'model', 0.9, 0.1, 0.9, 0.1, 0.9, 0.1, 0.9, 0.1, 0.9, 0.1, 0.9, 0.1, 0.9, 0.1, 0.9, 0.1, 0.9, 0.1, 0.9, 0.1, 0.9, 0.1, 0.1, CURRENT_TIMESTAMP)")
    override_get_db.commit()
    
    response = client.get(f"/artifact/model/{row_id}/rate")
    assert response.status_code == 200
    assert response.json()["net_score"] == 0.9

# === Lineage ===
def test_get_lineage(client, mock_services, override_get_db):
    cursor = override_get_db.cursor()
    cursor.execute("INSERT INTO artifacts (name, version, type, url, created_at, updated_at) VALUES ('m', '1', 'model', 'u', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)")
    row_id = cursor.lastrowid
    override_get_db.commit()
    
    response = client.get(f"/artifact/model/{row_id}/lineage")
    assert response.status_code == 200
    
# === Other Endpoints ===
def test_health_check(client):
    assert client.get("/health").status_code == 200

def test_reset(client):
    assert client.delete("/reset").status_code == 200

def test_not_implemented_endpoints(client):
    # Only verify endpoints that are genuinely not implemented or return 501
    assert client.get("/artifact/model/1/audit").status_code == 501
    # authenticate endpoint check removed as it depends on implementation details not provided
    # byName and cost are implemented, so they are removed from this test