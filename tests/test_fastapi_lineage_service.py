"""
Comprehensive tests for lineage_service.py
Targets 80%+ coverage including README parsing, lineage extraction, and database operations
"""

from unittest.mock import MagicMock, Mock, patch, AsyncMock, call

import pytest
import yaml

from fastapi_app.models import ArtifactLineageNode, ArtifactLineageEdge
from fastapi_app.services import lineage_service


# ========== Extract Metadata from README Tests ==========

@pytest.mark.asyncio
async def test_extract_metadata_provided_content():
    """Test extraction when README content is provided"""
    readme = """---
base_model: gpt-2
license: mit
---
# Model Card
"""
    artifact = {"id": 1, "s3_prefix": "prefix"}
    
    result = await lineage_service.extract_metadata_from_readme(artifact, readme)
    
    assert result is not None
    assert result["base_model"] == "gpt-2"
    assert result["license"] == "mit"


@pytest.mark.asyncio
async def test_extract_metadata_from_storage():
    """Test extraction from S3/storage"""
    with patch("fastapi_app.services.lineage_service.storage_adapter") as mock_storage:
        mock_storage.list_objects = AsyncMock(return_value=[
            {"Key": "prefix/README.md"},
            {"Key": "prefix/model.bin"}
        ])
        
        readme = """---
base_model: bert-base
---
Model description
"""
        mock_storage.get_from_storage.return_value = readme.encode()
        
        artifact = {"id": 1, "s3_prefix": "prefix"}
        result = await lineage_service.extract_metadata_from_readme(artifact)
        
        assert result is not None
        assert result["base_model"] == "bert-base"


@pytest.mark.asyncio
async def test_extract_metadata_case_insensitive():
    """Test case-insensitive README file matching"""
    with patch("fastapi_app.services.lineage_service.storage_adapter") as mock_storage:
        mock_storage.list_objects = AsyncMock(return_value=[
            {"Key": "prefix/readme.md"},  # Lowercase
        ])
        
        readme = "---\nbase_model: test\n---\n"
        mock_storage.get_from_storage.return_value = readme.encode()
        
        artifact = {"id": 1, "s3_prefix": "prefix"}
        result = await lineage_service.extract_metadata_from_readme(artifact)
        
        assert result is not None


@pytest.mark.asyncio
async def test_extract_metadata_no_readme_found():
    """Test when README is not found in storage"""
    with patch("fastapi_app.services.lineage_service.storage_adapter") as mock_storage:
        mock_storage.list_objects = AsyncMock(return_value=[
            {"Key": "prefix/model.bin"},
            {"Key": "prefix/config.json"}
        ])
        
        artifact = {"id": 1, "s3_prefix": "prefix"}
        result = await lineage_service.extract_metadata_from_readme(artifact)
        
        assert result is None


@pytest.mark.asyncio
async def test_extract_metadata_storage_error():
    """Test handling of storage errors"""
    with patch("fastapi_app.services.lineage_service.storage_adapter") as mock_storage:
        mock_storage.list_objects = AsyncMock(side_effect=Exception("S3 error"))
        
        artifact = {"id": 1, "s3_prefix": "prefix"}
        result = await lineage_service.extract_metadata_from_readme(artifact)
        
        assert result is None


@pytest.mark.asyncio
async def test_extract_metadata_no_frontmatter():
    """Test README without YAML frontmatter"""
    readme = "# Just a regular README\nNo frontmatter here"
    artifact = {"id": 1}
    
    result = await lineage_service.extract_metadata_from_readme(artifact, readme)
    
    assert result is None


@pytest.mark.asyncio
async def test_extract_metadata_invalid_yaml():
    """Test README with invalid YAML frontmatter"""
    readme = """---
base_model: [invalid yaml
   missing bracket
---
Content
"""
    artifact = {"id": 1}
    
    result = await lineage_service.extract_metadata_from_readme(artifact, readme)
    
    assert result is None


@pytest.mark.asyncio
async def test_extract_metadata_non_dict_yaml():
    """Test README with YAML that doesn't parse to dict"""
    readme = """---
- just
- a
- list
---
Content
"""
    artifact = {"id": 1}
    
    result = await lineage_service.extract_metadata_from_readme(artifact, readme)
    
    assert result is None


@pytest.mark.asyncio
async def test_extract_metadata_no_closing_delimiter():
    """Test README with only opening --- delimiter"""
    # Note: Ensure the content inside doesn't contain '---' or find() will match it
    readme = """---
base_model: test
# No closing delimiter here
Content continues
"""
    artifact = {"id": 1}
    
    result = await lineage_service.extract_metadata_from_readme(artifact, readme)
    
    assert result is None


# ========== Parse Lineage from Metadata Tests ==========

def test_parse_lineage_single_base_model():
    """Test parsing lineage with single base model"""
    with patch("fastapi_app.services.lineage_service.find_artifact_by_name") as mock_find:
        mock_find.return_value = {"id": 2, "name": "parent-model", "type": "model"}
        
        metadata = {"base_model": "parent-model"}
        nodes, edges = lineage_service.parse_lineage_from_metadata(metadata, 1, "child-model")
        
        # Should have 2 nodes (current + parent)
        assert len(nodes) == 2
        assert any(n.artifact_id == 1 for n in nodes)
        assert any(n.artifact_id == 2 for n in nodes)
        
        # Should have 1 edge (parent -> child)
        assert len(edges) == 1
        assert edges[0].from_node_artifact_id == 2
        assert edges[0].to_node_artifact_id == 1
        assert edges[0].relationship == "base_model"


def test_parse_lineage_list_base_models():
    """Test parsing lineage with list of base models"""
    with patch("fastapi_app.services.lineage_service.find_artifact_by_name") as mock_find:
        def mock_find_side_effect(name):
            if name == "model-a":
                return {"id": 2, "name": "model-a", "type": "model"}
            elif name == "model-b":
                return {"id": 3, "name": "model-b", "type": "model"}
            return None
        
        mock_find.side_effect = mock_find_side_effect
        
        metadata = {"base_model": ["model-a", "model-b"]}
        nodes, edges = lineage_service.parse_lineage_from_metadata(metadata, 1, "merged-model")
        
        assert len(nodes) == 3  # current + 2 parents
        assert len(edges) == 2


def test_parse_lineage_base_model_not_found():
    """Test when base model is not in registry"""
    with patch("fastapi_app.services.lineage_service.find_artifact_by_name") as mock_find:
        mock_find.return_value = None
        
        metadata = {"base_model": "unknown-model"}
        nodes, edges = lineage_service.parse_lineage_from_metadata(metadata, 1, "child")
        
        # Should only have current node
        assert len(nodes) == 1
        assert nodes[0].artifact_id == 1
        assert len(edges) == 0


def test_parse_lineage_empty_base_model():
    """Test with empty base_model string"""
    metadata = {"base_model": "   "}
    nodes, edges = lineage_service.parse_lineage_from_metadata(metadata, 1, "model")
    
    assert len(nodes) == 1
    assert len(edges) == 0


def test_parse_lineage_mixed_types_in_list():
    """Test list with non-string values"""
    with patch("fastapi_app.services.lineage_service.find_artifact_by_name") as mock_find:
        mock_find.return_value = {"id": 2, "name": "parent", "type": "model"}
        
        metadata = {"base_model": ["valid-model", None, 123, {"key": "val"}]}
        nodes, edges = lineage_service.parse_lineage_from_metadata(metadata, 1, "child")
        
        # Should only process valid string
        assert len(edges) == 1


def test_parse_lineage_no_base_model():
    """Test when metadata has no base_model field"""
    metadata = {"license": "mit", "tags": ["nlp"]}
    nodes, edges = lineage_service.parse_lineage_from_metadata(metadata, 1, "model")
    
    assert len(nodes) == 1
    assert len(edges) == 0


# ========== Find Artifact by Name Tests ==========

def test_find_artifact_exact_match():
    """Test exact name match"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchone.return_value = (1, "bert-base", "model")
        
        result = lineage_service.find_artifact_by_name("bert-base")
        
        assert result is not None
        assert result["id"] == 1
        assert result["name"] == "bert-base"


def test_find_artifact_partial_match():
    """Test partial name match"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        # First call (exact) returns None, second (partial) returns match
        mock_cursor.fetchone.side_effect = [None, (2, "my-bert-model", "model")]
        
        result = lineage_service.find_artifact_by_name("bert")
        
        assert result is not None
        assert result["id"] == 2


def test_find_artifact_with_organization():
    """Test stripping organization prefix"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        # First two queries fail, third succeeds with short name
        mock_cursor.fetchone.side_effect = [None, None, (3, "resnet-50", "model")]
        
        result = lineage_service.find_artifact_by_name("microsoft/resnet-50")
        
        assert result is not None
        assert result["id"] == 3


def test_find_artifact_short_name_partial():
    """Test partial match with short name fallback"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        # All fail except the last partial match with short name
        mock_cursor.fetchone.side_effect = [None, None, None, (4, "my-gpt2-model", "model")]
        
        result = lineage_service.find_artifact_by_name("openai/gpt2")
        
        assert result is not None


def test_find_artifact_not_found():
    """Test when artifact is not found"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchone.return_value = None
        
        result = lineage_service.find_artifact_by_name("nonexistent")
        
        assert result is None


def test_find_artifact_database_error():
    """Test database error handling"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db:
        mock_db.side_effect = Exception("Database connection failed")
        
        result = lineage_service.find_artifact_by_name("any-name")
        
        assert result is None


# ========== Save Lineage to DB Tests ==========

@pytest.mark.asyncio
async def test_save_lineage_to_db():
    """Test saving lineage edges to database"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        edges = [
            ArtifactLineageEdge(
                from_node_artifact_id=2,
                to_node_artifact_id=1,
                relationship="base_model"
            )
        ]
        
        await lineage_service.save_lineage_to_db(1, edges)
        
        # Verify DELETE was called
        assert any("DELETE" in str(call) for call in mock_cursor.execute.call_args_list)
        # Verify INSERT was called
        assert any("INSERT" in str(call) for call in mock_cursor.execute.call_args_list)
        mock_conn.commit.assert_called_once()


@pytest.mark.asyncio
async def test_save_lineage_empty_edges():
    """Test saving empty edge list (clearing lineage)"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        await lineage_service.save_lineage_to_db(1, [])
        
        # Should still delete old edges
        mock_cursor.execute.assert_called()
        mock_conn.commit.assert_called_once()


@pytest.mark.asyncio
async def test_save_lineage_database_error():
    """Test database error during save"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db:
        mock_db.side_effect = Exception("Database error")
        
        edges = [ArtifactLineageEdge(from_node_artifact_id=2, to_node_artifact_id=1, relationship="base")]
        
        with pytest.raises(Exception):
            await lineage_service.save_lineage_to_db(1, edges)


# ========== Get Lineage from DB Tests ==========

@pytest.mark.asyncio
async def test_get_lineage_from_db_with_edges():
    """Test getting lineage graph with edges"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        # Mock BFS query results
        mock_cursor.fetchall.return_value = [
            (2, 1, "base_model", "readme_metadata", "parent", "child")
        ]
        
        result = await lineage_service.get_lineage_from_db(1)
        
        assert len(result.nodes) >= 1
        assert len(result.edges) >= 1


@pytest.mark.asyncio
async def test_get_lineage_from_db_no_edges():
    """Test getting lineage for artifact with no relationships"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        # No edges found, then fetch artifact itself
        mock_cursor.fetchall.return_value = []
        mock_cursor.fetchone.return_value = (1, "solo-model")
        
        result = await lineage_service.get_lineage_from_db(1)
        
        assert len(result.nodes) == 1
        assert result.nodes[0].artifact_id == 1
        assert len(result.edges) == 0


@pytest.mark.asyncio
async def test_get_lineage_bfs_traversal():
    """Test BFS traversal of lineage graph"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        # Track which ID is being queried in execute call
        # Then return appropriate data in fetchall
        
        current_query_id = [None]
        
        def mock_execute(query, params):
            # Capture the parameter passed to execute (the artifact ID)
            if params and len(params) > 0:
                current_query_id[0] = params[0]
            
        mock_cursor.execute.side_effect = mock_execute
        
        def mock_fetchall():
            query_id = current_query_id[0]
            if query_id == 1:
                return [(2, 1, "base_model", "meta", "parent", "child")]
            elif query_id == 2:
                return [(3, 2, "base_model", "meta", "grandparent", "parent")]
            else:
                return []
        
        mock_cursor.fetchall.side_effect = mock_fetchall
        
        result = await lineage_service.get_lineage_from_db(1)
        
        # Should traverse up to grandparent (3 nodes: 1, 2, 3)
        assert len(result.nodes) >= 3


@pytest.mark.asyncio
async def test_get_lineage_deduplication():
    """Test that duplicate edges are not added"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db:
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        # Return same edge twice
        mock_cursor.fetchall.return_value = [
            (2, 1, "base_model", "meta", "parent", "child"),
            (2, 1, "base_model", "meta", "parent", "child")
        ]
        
        result = await lineage_service.get_lineage_from_db(1)
        
        # Should only have 1 edge despite duplicate
        assert len(result.edges) == 1


@pytest.mark.asyncio
async def test_get_lineage_database_error():
    """Test database error handling"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db:
        mock_db.side_effect = Exception("Database error")
        
        with pytest.raises(Exception):
            await lineage_service.get_lineage_from_db(1)


# ========== Build Lineage Graph Tests ==========

@pytest.mark.asyncio
async def test_build_lineage_graph_success():
    """Test successful lineage graph building"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db, \
         patch("fastapi_app.services.lineage_service.extract_metadata_from_readme") as mock_extract, \
         patch("fastapi_app.services.lineage_service.find_artifact_by_name") as mock_find, \
         patch("fastapi_app.services.lineage_service.save_lineage_to_db") as mock_save, \
         patch("fastapi_app.services.lineage_service.get_lineage_from_db") as mock_get:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchone.return_value = (1, "model", "model", "prefix", "key", "url")
        mock_extract.return_value = {"base_model": "parent"}
        mock_find.return_value = {"id": 2, "name": "parent", "type": "model"}
        mock_get.return_value = MagicMock(nodes=[], edges=[])
        
        result = await lineage_service.build_lineage_graph(1)
        
        mock_save.assert_called_once()


@pytest.mark.asyncio
async def test_build_lineage_artifact_not_found():
    """Test when artifact doesn't exist"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db, \
         patch("fastapi_app.services.lineage_service.get_lineage_from_db") as mock_get:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchone.return_value = None
        
        # The service catches Exception and calls get_lineage_from_db fallback
        await lineage_service.build_lineage_graph(999)
        
        # Verify fallback was called
        mock_get.assert_called_with(999)


@pytest.mark.asyncio
async def test_build_lineage_not_a_model():
    """Test when artifact is not a model"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db, \
         patch("fastapi_app.services.lineage_service.get_lineage_from_db") as mock_get:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchone.return_value = (1, "data", "dataset", "p", "k", "url")
        
        # The service catches Exception (ValueError) and calls get_lineage_from_db fallback
        await lineage_service.build_lineage_graph(1)
        
        # Verify fallback was called
        mock_get.assert_called_with(1)


@pytest.mark.asyncio
async def test_build_lineage_no_metadata():
    """Test when no metadata is found"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db, \
         patch("fastapi_app.services.lineage_service.extract_metadata_from_readme") as mock_extract, \
         patch("fastapi_app.services.lineage_service.save_lineage_to_db") as mock_save, \
         patch("fastapi_app.services.lineage_service.get_lineage_from_db") as mock_get:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchone.return_value = (1, "model", "model", "p", "k", "url")
        mock_extract.return_value = None
        mock_get.return_value = MagicMock(nodes=[], edges=[])
        
        result = await lineage_service.build_lineage_graph(1)
        
        # Should clear edges when no metadata
        mock_save.assert_called_with(1, [])


@pytest.mark.asyncio
async def test_build_lineage_no_edges_parsed():
    """Test when metadata exists but no lineage edges"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db, \
         patch("fastapi_app.services.lineage_service.extract_metadata_from_readme") as mock_extract, \
         patch("fastapi_app.services.lineage_service.save_lineage_to_db") as mock_save, \
         patch("fastapi_app.services.lineage_service.get_lineage_from_db") as mock_get:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchone.return_value = (1, "model", "model", "p", "k", "url")
        mock_extract.return_value = {"license": "mit"}  # No base_model
        mock_get.return_value = MagicMock(nodes=[], edges=[])
        
        result = await lineage_service.build_lineage_graph(1)
        
        # Should save empty edges
        mock_save.assert_called_with(1, [])


@pytest.mark.asyncio
async def test_build_lineage_with_readme_content():
    """Test building with pre-provided README content"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db, \
         patch("fastapi_app.services.lineage_service.extract_metadata_from_readme") as mock_extract, \
         patch("fastapi_app.services.lineage_service.save_lineage_to_db") as mock_save, \
         patch("fastapi_app.services.lineage_service.get_lineage_from_db") as mock_get:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchone.return_value = (1, "model", "model", "p", "k", "url")
        mock_extract.return_value = {"base_model": "parent"}
        mock_get.return_value = MagicMock(nodes=[], edges=[])
        
        readme = "---\nbase_model: parent\n---\n"
        result = await lineage_service.build_lineage_graph(1, readme_content=readme)
        
        # Should pass README to extract function
        mock_extract.assert_called_with(
            {"id": 1, "name": "model", "type": "model", "s3_prefix": "p", "zip_key": "k", "url": "url"},
            readme
        )


@pytest.mark.asyncio
async def test_build_lineage_error_fallback():
    """Test fallback to DB lineage on error"""
    with patch("fastapi_app.services.lineage_service.get_db") as mock_db, \
         patch("fastapi_app.services.lineage_service.extract_metadata_from_readme") as mock_extract, \
         patch("fastapi_app.services.lineage_service.get_lineage_from_db") as mock_get:
        
        mock_conn = MagicMock()
        mock_cursor = MagicMock()
        mock_db.return_value.__enter__.return_value = mock_conn
        mock_conn.cursor.return_value = mock_cursor
        
        mock_cursor.fetchone.return_value = (1, "model", "model", "p", "k", "url")
        mock_extract.side_effect = Exception("Extraction failed")
        mock_get.return_value = MagicMock(nodes=[], edges=[])
        
        result = await lineage_service.build_lineage_graph(1)
        
        # Should fall back to get_lineage_from_db
        assert mock_get.called