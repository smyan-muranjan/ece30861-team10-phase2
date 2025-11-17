"""Comprehensive tests for db.py module."""

import json
import os
import pytest
import tempfile
import sqlite3
from typing import Any, Dict
from unittest.mock import patch, MagicMock

# Import the module to test
import src.db as db


@pytest.fixture
def temp_db_dir():
    """Create a temporary directory for test database."""
    with tempfile.TemporaryDirectory() as tmpdir:
        old_db_dir = os.environ.get("DB_DIR")
        os.environ["DB_DIR"] = tmpdir
        # Reset initialization flag
        db._db_initialized = False
        yield tmpdir
        # Restore
        if old_db_dir:
            os.environ["DB_DIR"] = old_db_dir
        else:
            os.environ.pop("DB_DIR", None)
        db._db_initialized = False


class TestOpenCloseDB:
    """Test open_db and close_db functions."""

    def test_open_db_with_no_path(self, temp_db_dir):
        """Test open_db with no path argument."""
        conn = db.open_db()
        assert conn is not None
        conn.close()

    def test_open_db_with_path_ignored(self, temp_db_dir):
        """Test that open_db ignores path argument."""
        conn = db.open_db("/some/random/path")
        # Should still use DB_DIR environment variable
        assert conn is not None
        conn.close()

    def test_open_db_returns_connection(self, temp_db_dir):
        """Test open_db returns working connection."""
        conn = db.open_db()
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        result = cursor.fetchone()
        assert result[0] == 1
        conn.close()

    def test_close_db_closes_connection(self, temp_db_dir):
        """Test close_db properly closes connection."""
        conn = db.open_db()
        db.close_db(conn)
        with pytest.raises(sqlite3.ProgrammingError):
            conn.execute("SELECT 1")

    def test_close_db_with_none_connection(self):
        """Test close_db handles None without error."""
        db.close_db(None)  # Should not raise


class TestDatabaseOperations:
    """Test all database operations in db.py."""

    def test_full_workflow(self, temp_db_dir):
        """Test complete workflow: create, update, query, delete."""
        # Create resource
        base = {"name": "workflow-test", "url": "https://example.com"}
        files = [{"path": "test.txt", "ext": ".txt", "size_bytes": 100}]
        rid = db.upsert_resource(None, "CODE", "workflow:test", base, files)
        assert rid > 0

        # Add metric
        db.upsert_metric(None, rid, "quality", 0.85, 150, {"note": "test"}, "v1", ["fp"])

        # Query
        resources = db.query_resources({"name": "workflow-test"})
        assert len(resources) == 1
        assert resources[0]["resource_id"] == rid

        # Get metric
        metric = db.latest_metric(rid, "quality")
        assert metric["value"] == 0.85

        # Delete
        db.delete_resource(rid)
        deleted = db.get_resource_by_id(rid)
        assert deleted is None

    def test_upsert_multiple_resources(self, temp_db_dir):
        """Test creating multiple resources."""
        resource_ids = []
        for i in range(5):
            rid = db.upsert_resource(
                None, "MODEL", f"test:model{i}", {"name": f"model{i}"}, []
            )
            resource_ids.append(rid)
            assert rid > 0

        # Check all IDs are unique
        assert len(set(resource_ids)) == 5

        resources = db.query_resources({"category": "MODEL"})
        assert len(resources) >= 5  # At least 5, may be more from other tests

    def test_resource_with_complex_aux_data(self, temp_db_dir):
        """Test storing complex auxiliary data."""
        aux_data = {
            "tags": ["ml", "nlp"],
            "metadata": {"author": "test", "year": 2024},
            "scores": [0.1, 0.2, 0.3],
        }
        base = {"aux": aux_data}
        rid = db.upsert_resource(None, "DATASET", "test:aux", base, [])

        resource = db.get_resource_by_id(rid)
        assert resource["aux"]["tags"] == ["ml", "nlp"]
        assert resource["aux"]["metadata"]["year"] == 2024

    def test_resource_id_by_key_helper(self, temp_db_dir):
        """Test resource_id_by_key helper function."""
        rid = db.upsert_resource(None, "CODE", "test:key123", {}, [])
        found_id = db.resource_id_by_key("test:key123")
        assert found_id == rid

    def test_query_with_multiple_filters(self, temp_db_dir):
        """Test querying with category and name filters."""
        db.upsert_resource(None, "CODE", "t1", {"name": "proj1"}, [])
        db.upsert_resource(None, "CODE", "t2", {"name": "proj2"}, [])
        db.upsert_resource(None, "MODEL", "t3", {"name": "proj1"}, [])

        results = db.query_resources({"category": "CODE", "name": "proj1"})
        assert len(results) == 1
        assert results[0]["category"] == "CODE"
        assert results[0]["name"] == "proj1"
