"""Additional test cases for db.py to improve coverage to 80%+."""

import logging
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from src import db


class TestConvertDecimals:
    """Test convert_decimals function."""

    def test_convert_decimals_list(self):
        """Test converting list with Decimals."""
        input_list = [Decimal('1.5'), Decimal('2.0'), 'string']
        result = db.convert_decimals(input_list)
        assert result == [1.5, 2, 'string']

    def test_convert_decimals_dict(self):
        """Test converting dict with Decimals."""
        input_dict = {'a': Decimal('1.5'), 'b': Decimal('2.0'), 'c': 'text'}
        result = db.convert_decimals(input_dict)
        assert result == {'a': 1.5, 'b': 2, 'c': 'text'}

    def test_convert_decimals_nested(self):
        """Test converting nested structures."""
        input_data = {
            'list': [Decimal('1.0'), {'nested': Decimal('2.5')}],
            'value': Decimal('3.0')
        }
        result = db.convert_decimals(input_data)
        assert result == {'list': [1, {'nested': 2.5}], 'value': 3}

    def test_convert_decimals_integer(self):
        """Test Decimal that represents an integer."""
        result = db.convert_decimals(Decimal('10.0'))
        assert result == 10
        assert isinstance(result, int)

    def test_convert_decimals_float(self):
        """Test Decimal that represents a float."""
        result = db.convert_decimals(Decimal('10.5'))
        assert result == 10.5
        assert isinstance(result, float)

    def test_convert_decimals_passthrough(self):
        """Test non-Decimal values pass through unchanged."""
        assert db.convert_decimals('string') == 'string'
        assert db.convert_decimals(42) == 42
        assert db.convert_decimals(None) is None


class TestPythonToDynamoDB:
    """Test python_to_dynamodb function."""

    def test_python_to_dynamodb_float(self):
        """Test converting float to Decimal."""
        result = db.python_to_dynamodb(3.14)
        assert isinstance(result, Decimal)
        assert float(result) == 3.14

    def test_python_to_dynamodb_dict(self):
        """Test converting dict with floats."""
        input_dict = {'score': 0.85, 'count': 10}
        result = db.python_to_dynamodb(input_dict)
        assert isinstance(result['score'], Decimal)
        assert result['count'] == 10

    def test_python_to_dynamodb_list(self):
        """Test converting list with floats."""
        input_list = [1.5, 2.7, 'text']
        result = db.python_to_dynamodb(input_list)
        assert isinstance(result[0], Decimal)
        assert isinstance(result[1], Decimal)
        assert result[2] == 'text'

    def test_python_to_dynamodb_nested(self):
        """Test converting nested structures."""
        input_data = {'metrics': {'score': 0.9}, 'values': [1.1, 2.2]}
        result = db.python_to_dynamodb(input_data)
        assert isinstance(result['metrics']['score'], Decimal)
        assert isinstance(result['values'][0], Decimal)


class TestUpsertResource:
    """Test upsert_resource error paths and edge cases."""

    @patch('src.db._get_table')
    def test_upsert_resource_with_dict_files(self, mock_get_table):
        """Test upserting with dict-based file objects."""
        mock_table = mock_get_table.return_value
        mock_table.query.return_value = {'Items': []}
        mock_table.update_item.return_value = {'Attributes': {'next_id': 1}}
        mock_table.put_item.return_value = {}
        
        files = [
            {'path': '/test/file.py', 'ext': '.py', 'size_bytes': 1024},
            {'path': '/test/file2.py', 'ext': '.py', 'size_bytes': None}  # Test None size
        ]
        
        result = db.upsert_resource(
            conn=None,
            category='CODE',
            canonical_key='code::test::1',
            base={'url': 'http://test.com'},
            files=files
        )
        
        assert result == 1
        mock_table.put_item.assert_called_once()

    @patch('src.db._get_table')
    def test_upsert_resource_with_object_files(self, mock_get_table):
        """Test upserting with object-based file objects."""
        mock_table = mock_get_table.return_value
        mock_table.query.return_value = {'Items': []}
        mock_table.update_item.return_value = {'Attributes': {'next_id': 2}}
        mock_table.put_item.return_value = {}
        
        # Mock file object with attributes
        file_obj = MagicMock()
        file_obj.path = '/test/file.py'
        file_obj.ext = '.py'
        file_obj.size_bytes = 2048
        
        result = db.upsert_resource(
            conn=None,
            category='CODE',
            canonical_key='code::test::2',
            base={'url': 'http://test.com'},
            files=[file_obj]
        )
        
        assert result == 2

    @patch('src.db._get_table')
    def test_upsert_resource_update_existing(self, mock_get_table, caplog):
        """Test updating an existing resource."""
        mock_table = mock_get_table.return_value
        caplog.set_level(logging.INFO)
        mock_table.query.return_value = {
            'Items': [{'resource_id': 42, 'canonical_key': 'code::test::1'}]
        }
        mock_table.put_item.return_value = {}
        
        result = db.upsert_resource(
            conn=None,
            category='CODE',
            canonical_key='code::test::1',
            base={'url': 'http://test.com'},
            files=[]
        )
        
        assert result == 42
        assert "Updating existing resource_id=42" in caplog.text

    @patch('src.db._get_table')
    def test_upsert_resource_client_error(self, mock_get_table, caplog):
        """Test ClientError during upsert."""
        mock_table = mock_get_table.return_value
        caplog.set_level(logging.ERROR)
        from botocore.exceptions import ClientError
        
        mock_table.query.side_effect = ClientError(
            {'Error': {'Code': 'ResourceNotFoundException', 'Message': 'Table not found'}},
            'Query'
        )
        
        with pytest.raises(ClientError):
            db.upsert_resource(
                conn=None,
                category='CODE',
                canonical_key='code::test::1',
                base={'url': 'http://test.com'},
                files=[]
            )
        
        assert "DynamoDB error in upsert_resource" in caplog.text

    @patch('src.db._get_table')
    def test_upsert_resource_generic_exception(self, mock_get_table, caplog):
        """Test generic exception during upsert."""
        mock_table = mock_get_table.return_value
        caplog.set_level(logging.ERROR)
        mock_table.query.side_effect = Exception("Unexpected error")
        
        with pytest.raises(Exception, match="Unexpected error"):
            db.upsert_resource(
                conn=None,
                category='CODE',
                canonical_key='code::test::1',
                base={'url': 'http://test.com'},
                files=[]
            )
        
        assert "Error in upsert_resource" in caplog.text


class TestGetNextResourceId:
    """Test _get_next_resource_id fallback logic."""

    @patch('src.db._get_table')
    def test_get_next_resource_id_success(self, mock_get_table):
        """Test successful counter increment."""
        mock_table = mock_get_table.return_value
        mock_table.update_item.return_value = {
            'Attributes': {'next_id': 100}
        }
        
        result = db._get_next_resource_id()
        assert result == 100

    @patch('src.db._get_table')
    def test_get_next_resource_id_fallback(self, mock_get_table, caplog):
        """Test fallback to scanning for max ID."""
        mock_table = mock_get_table.return_value
        caplog.set_level(logging.ERROR)
        mock_table.update_item.side_effect = Exception("Counter failed")
        mock_table.scan.return_value = {
            'Items': [
                {'resource_id': 5},
                {'resource_id': 10},
                {'resource_id': 3}
            ]
        }
        
        result = db._get_next_resource_id()
        assert result == 11
        assert "Error getting next resource ID" in caplog.text

    @patch('src.db._get_table')
    def test_get_next_resource_id_fallback_empty(self, mock_get_table, caplog):
        """Test fallback when no items exist."""
        mock_table = mock_get_table.return_value
        caplog.set_level(logging.ERROR)
        mock_table.update_item.side_effect = Exception("Counter failed")
        mock_table.scan.return_value = {'Items': []}
        
        result = db._get_next_resource_id()
        assert result == 1


class TestUpsertMetric:
    """Test upsert_metric error paths."""

    @patch('src.db._get_table')
    def test_upsert_metric_success(self, mock_get_table, caplog):
        """Test successful metric upsert."""
        mock_table = mock_get_table.return_value
        caplog.set_level(logging.DEBUG)
        mock_table.update_item.return_value = {}
        
        db.upsert_metric(
            conn=None,
            resource_id=1,
            metric_name='TestMetric',
            value=0.85,
            latency_ms=100,
            aux={'detail': 'test'},
            metric_version='v1',
            input_fingerprint_parts=['MODEL', 'test', '1']
        )
        
        assert "Stored metric TestMetric for resource_id=1" in caplog.text

    @patch('src.db._get_table')
    def test_upsert_metric_client_error(self, mock_get_table, caplog):
        """Test ClientError during metric upsert."""
        mock_table = mock_get_table.return_value
        caplog.set_level(logging.ERROR)
        from botocore.exceptions import ClientError
        
        mock_table.update_item.side_effect = ClientError(
            {'Error': {'Code': 'ValidationException', 'Message': 'Invalid update'}},
            'UpdateItem'
        )
        
        with pytest.raises(ClientError):
            db.upsert_metric(
                conn=None,
                resource_id=1,
                metric_name='TestMetric',
                value=0.85,
                latency_ms=100,
                aux={},
                metric_version='v1',
                input_fingerprint_parts=['MODEL', 'test', '1']
            )
        
        assert "DynamoDB error in upsert_metric" in caplog.text

    @patch('src.db._get_table')
    def test_upsert_metric_generic_exception(self, mock_get_table, caplog):
        """Test generic exception during metric upsert."""
        mock_table = mock_get_table.return_value
        caplog.set_level(logging.ERROR)
        mock_table.update_item.side_effect = Exception("Unexpected")
        
        with pytest.raises(Exception, match="Unexpected"):
            db.upsert_metric(
                conn=None,
                resource_id=1,
                metric_name='TestMetric',
                value=0.85,
                latency_ms=100,
                aux={},
                metric_version='v1',
                input_fingerprint_parts=['MODEL', 'test', '1']
            )
        
        assert "Error in upsert_metric" in caplog.text


class TestGetResourceById:
    """Test get_resource_by_id error handling."""

    @patch('src.db._get_table')
    def test_get_resource_by_id_not_found(self, mock_get_table):
        """Test getting non-existent resource."""
        mock_table = mock_get_table.return_value
        mock_table.get_item.return_value = {}
        
        result = db.get_resource_by_id(999)
        assert result is None

    @patch('src.db._get_table')
    def test_get_resource_by_id_client_error(self, mock_get_table, caplog):
        """Test ClientError during get."""
        mock_table = mock_get_table.return_value
        caplog.set_level(logging.ERROR)
        from botocore.exceptions import ClientError
        
        mock_table.get_item.side_effect = ClientError(
            {'Error': {'Code': 'ResourceNotFoundException', 'Message': 'Not found'}},
            'GetItem'
        )
        
        result = db.get_resource_by_id(1)
        assert result is None
        assert "DynamoDB error in get_resource_by_id" in caplog.text


class TestGetResourceByCanonicalKey:
    """Test get_resource_by_canonical_key error handling."""

    @patch('src.db._get_table')
    def test_get_resource_by_key_not_found(self, mock_get_table):
        """Test getting non-existent resource by key."""
        mock_table = mock_get_table.return_value
        mock_table.query.return_value = {'Items': []}
        
        result = db.get_resource_by_canonical_key('code::test::1')
        assert result is None

    @patch('src.db._get_table')
    def test_get_resource_by_key_client_error(self, mock_get_table, caplog):
        """Test ClientError during query."""
        mock_table = mock_get_table.return_value
        caplog.set_level(logging.ERROR)
        from botocore.exceptions import ClientError
        
        mock_table.query.side_effect = ClientError(
            {'Error': {'Code': 'ValidationException', 'Message': 'Invalid'}},
            'Query'
        )
        
        result = db.get_resource_by_canonical_key('code::test::1')
        assert result is None
        assert "DynamoDB error in get_resource_by_canonical_key" in caplog.text


class TestDeleteResource:
    """Test delete_resource error handling."""

    @patch('src.db._get_table')
    def test_delete_resource_success(self, mock_get_table, caplog):
        """Test successful deletion."""
        mock_table = mock_get_table.return_value
        caplog.set_level(logging.INFO)
        mock_table.delete_item.return_value = {}
        
        result = db.delete_resource(1)
        assert result is True
        assert "Deleted resource_id=1" in caplog.text

    @patch('src.db._get_table')
    def test_delete_resource_client_error(self, mock_get_table, caplog):
        """Test ClientError during deletion."""
        mock_table = mock_get_table.return_value
        caplog.set_level(logging.ERROR)
        from botocore.exceptions import ClientError
        
        mock_table.delete_item.side_effect = ClientError(
            {'Error': {'Code': 'ResourceNotFoundException', 'Message': 'Not found'}},
            'DeleteItem'
        )
        
        result = db.delete_resource(1)
        assert result is False
        assert "DynamoDB error in delete_resource" in caplog.text


class TestDynamoDBConnection:
    """Test DynamoDBConnection shim class."""

    def test_dynamodb_connection_commit(self):
        """Test commit (no-op)."""
        conn = db.DynamoDBConnection(None)
        conn.commit()  # Should not raise

    def test_dynamodb_connection_rollback(self, caplog):
        """Test rollback (no-op with warning)."""
        caplog.set_level(logging.WARNING)
        conn = db.DynamoDBConnection(None)
        conn.rollback()
        assert "Rollback called on DynamoDB" in caplog.text

    def test_dynamodb_connection_close(self):
        """Test close (no-op)."""
        conn = db.DynamoDBConnection(None)
        conn.close()  # Should not raise

    def test_dynamodb_connection_execute_not_implemented(self):
        """Test execute raises NotImplementedError."""
        conn = db.DynamoDBConnection(None)
        with pytest.raises(NotImplementedError, match="Use specific DynamoDB functions"):
            conn.execute("SELECT * FROM test")

    def test_dynamodb_connection_executemany_not_implemented(self):
        """Test executemany raises NotImplementedError."""
        conn = db.DynamoDBConnection(None)
        with pytest.raises(NotImplementedError, match="Use specific DynamoDB functions"):
            conn.executemany("INSERT INTO test VALUES (?)", [(1,), (2,)])


class TestLatestMetric:
    """Test latest_metric function."""

    @patch('src.db._get_table')
    def test_latest_metric_resource_not_found(self, mock_get_table, caplog):
        """Test when resource doesn't exist."""
        mock_table = mock_get_table.return_value
        caplog.set_level(logging.WARNING)
        mock_table.get_item.return_value = {}
        
        result = db.latest_metric(None, 999, 'TestMetric')
        assert result is None
        assert "Resource 999 not found" in caplog.text

    @patch('src.db._get_table')
    def test_latest_metric_metric_not_found(self, mock_get_table, caplog):
        """Test when metric doesn't exist for resource."""
        mock_table = mock_get_table.return_value
        caplog.set_level(logging.WARNING)
        mock_table.get_item.return_value = {
            'Item': {'resource_id': 1, 'metric_data': {}}
        }
        
        result = db.latest_metric(None, 1, 'NonExistentMetric')
        assert result is None
        assert "Metric NonExistentMetric not found" in caplog.text

    @patch('src.db._get_table')
    def test_latest_metric_client_error(self, mock_get_table, caplog):
        """Test ClientError during get."""
        mock_table = mock_get_table.return_value
        caplog.set_level(logging.ERROR)
        from botocore.exceptions import ClientError
        
        mock_table.get_item.side_effect = ClientError(
            {'Error': {'Code': 'ProvisionedThroughputExceededException', 'Message': 'Throttled'}},
            'GetItem'
        )
        
        result = db.latest_metric(None, 1, 'TestMetric')
        assert result is None
        assert "DynamoDB error in latest_metric" in caplog.text

    @patch('src.db._get_table')
    def test_latest_metric_generic_exception(self, mock_get_table, caplog):
        """Test generic exception."""
        mock_table = mock_get_table.return_value
        caplog.set_level(logging.ERROR)
        mock_table.get_item.side_effect = Exception("Unexpected")
        
        result = db.latest_metric(None, 1, 'TestMetric')
        assert result is None
        assert "Error in latest_metric" in caplog.text


class TestLinkResources:
    """Test link_resources compatibility function."""

    def test_link_resources_warning(self, caplog):
        """Test that link_resources logs a warning."""
        caplog.set_level(logging.WARNING)
        db.link_resources(None, 1, 2, 'code')
        assert "link_resources called but not implemented" in caplog.text


class TestResourceIdByKey:
    """Test resource_id_by_key wrapper function."""

    @patch('src.db.get_resource_by_canonical_key')
    def test_resource_id_by_key_found(self, mock_get):
        """Test getting resource ID when found."""
        mock_get.return_value = {'resource_id': 42, 'canonical_key': 'code::test::1'}
        
        result = db.resource_id_by_key('code::test::1')
        assert result == 42

    @patch('src.db.get_resource_by_canonical_key')
    def test_resource_id_by_key_not_found(self, mock_get):
        """Test getting resource ID when not found."""
        mock_get.return_value = None
        
        result = db.resource_id_by_key('code::test::999')
        assert result is None
