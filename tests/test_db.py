"""Tests for DynamoDB-based db.py public API using mocks for full coverage."""

from decimal import Decimal
from unittest.mock import patch

import pytest

# If your db.py is in src/db.py, import accordingly:
from src import db


@pytest.fixture(autouse=True)
def mock_table():
    with patch("src.db._get_table") as mock_get_table:
        mock_table = mock_get_table.return_value
        yield mock_table


def test_upsert_resource_creates_new(mock_table):
    """Test upsert_resource creates new resource if not exists (query returns no rows)."""
    mock_table.query.return_value = {'Items': []}
    mock_table.update_item.return_value = {'Attributes': {'next_id': 1}}
    mock_table.put_item.return_value = {}
    conn = db.open_db()
    rid = db.upsert_resource(conn, category="MODEL", canonical_key="foo::bar::1",
                             base={"url": "x"}, files=[])
    assert rid == 1
    assert mock_table.put_item.called


def test_upsert_resource_updates_existing(mock_table):
    """Test upsert_resource returns existing id (query finds row)."""
    mock_table.query.return_value = {'Items': [{'resource_id': 42, 'canonical_key': 'foo::bar::1'}]}
    mock_table.put_item.return_value = {}
    conn = db.open_db()
    rid = db.upsert_resource(conn, category="MODEL", canonical_key="foo::bar::1",
                             base={"url": "x"}, files=[])
    assert rid == 42


def test_upsert_metric(mock_table):
    """Test upsert_metric writes metric data."""
    mock_table.update_item.return_value = {}
    conn = db.open_db()
    db.upsert_metric(
        conn, resource_id=1, metric_name="Quality",
        value=0.9, latency_ms=17, aux={}, metric_version="v1", input_fingerprint_parts=["foo"]
    )
    assert mock_table.update_item.called


def test_get_resource_by_id_found(mock_table):
    """Test get_resource_by_id gets resource by id present."""
    mock_table.get_item.return_value = {'Item': {'resource_id': 7, 'canonical_key': 'c',
                                                 'category': 'MODEL'}}
    assert db.get_resource_by_id(7)['resource_id'] == 7


def test_get_resource_by_id_not_found(mock_table):
    """Test get_resource_by_id missing id returns None."""
    mock_table.get_item.return_value = {}
    assert db.get_resource_by_id(404) is None


def test_get_resource_by_canonical_key_found(mock_table):
    """Test get_resource_by_canonical_key returns matching row."""
    mock_table.query.return_value = {'Items': [{'resource_id': 8, 'canonical_key': 'abc'}]}
    assert db.get_resource_by_canonical_key('abc')['resource_id'] == 8


def test_get_resource_by_canonical_key_notfound(mock_table):
    """Test get_resource_by_canonical_key returns None if no match."""
    mock_table.query.return_value = {'Items': []}
    assert db.get_resource_by_canonical_key('nope') is None


def test_delete_resource_success(mock_table):
    """Test delete_resource returns True on deletion."""
    mock_table.delete_item.return_value = {}
    assert db.delete_resource(45) is True
    assert mock_table.delete_item.called


def test_latest_metric_found(mock_table):
    """Test latest_metric fetches value."""
    mock_table.get_item.return_value = {
        'Item': {
            'resource_id': 9,
            'metric_data': {
                'CodeQuality': {
                    'value': Decimal('0.88'),
                    'latency_ms': Decimal('22')
                }
            }
        }
    }
    r = db.latest_metric(None, 9, "CodeQuality")
    assert r['value'] == 0.88


def test_latest_metric_not_found(mock_table):
    """Test latest_metric returns None if not found."""
    mock_table.get_item.return_value = {'Item': {'resource_id': 10, 'metric_data': {}}}
    assert db.latest_metric(None, 10, "NonExistent") is None
    mock_table.get_item.return_value = {}
    assert db.latest_metric(None, 100, "Any") is None


def test_convert_decimals_nested():
    """Test convert_decimals on nested dict and lists."""
    d = {"a": Decimal("1.23"), "b": [Decimal("2.0"), {"c": Decimal("0.7")}]}
    result = db.convert_decimals(d)
    assert result["a"] == 1.23
    assert result["b"][0] == 2.0
    assert result["b"][1]["c"] == 0.7
