
import logging
from fastapi.testclient import TestClient
from fastapi_app.main import app

client = TestClient(app)

def test_logging_middleware(caplog):
    """
    Test that the logging middleware correctly logs request details.
    """
    # Set log level to INFO to capture our middleware logs
    caplog.set_level(logging.INFO)
    
    # Define test data
    artifact_type = "model"
    payload = {
        "url": "https://github.com/test/repo",
        "extra_field": "should_be_logged"
    }
    headers = {
        "X-Authorization": "secret_token",
        "Custom-Header": "test_value"
    }
    
    # Make a request (it might fail with 400/404 etc, but we only care about logs)
    # We use a non-existent endpoint or a valid one. 
    # Let's use the artifact endpoint but expect failure due to missing auth or db
    # We just want to see the logs.
    response = client.post(
        f"/artifact/{artifact_type}",
        json=payload,
        headers=headers
    )
    
    # Check logs
    # 1. Method and URL
    assert f"Incoming Request: POST http://testserver/artifact/{artifact_type}" in caplog.text
    
    # 2. Headers
    assert "custom-header" in caplog.text
    assert "test_value" in caplog.text
    # Check redaction
    assert "secret_token" not in caplog.text
    assert "[REDACTED]" in caplog.text
    
    # 3. Body
    assert "Body (JSON):" in caplog.text
    assert "extra_field" in caplog.text
    assert "should_be_logged" in caplog.text
