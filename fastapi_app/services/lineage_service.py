"""
Lineage Service
Extracts and builds lineage graphs from artifact config.json files
"""

import json
import logging
import zipfile
from io import BytesIO
from typing import Dict, List, Optional, Tuple

from ..database import get_db
from ..models import ArtifactLineageEdge, ArtifactLineageGraph, ArtifactLineageNode
from . import storage_adapter

logger = logging.getLogger(__name__)


async def extract_config_json(artifact: Dict) -> Optional[Dict]:
    """
    Extract config.json from stored artifact

    Args:
        artifact: Artifact dictionary with s3_prefix or zip_key

    Returns:
        Parsed config.json as dictionary, or None if not found
    """
    try:
        # Try to get from zip_key first (if artifact was zipped)
        if artifact.get("zip_key"):
            zip_key = artifact["zip_key"]
            logger.info(f"Extracting config.json from zip: {zip_key}")

            # Get zip file from storage
            zip_content = storage_adapter.get_from_storage(zip_key)

            # Extract config.json from zip
            with zipfile.ZipFile(BytesIO(zip_content), 'r') as zip_file:
                # Try common paths for config.json
                config_paths = [
                    'config.json',
                    'model/config.json',
                    'pytorch_model/config.json',
                    'tf_model/config.json',
                ]

                for config_path in config_paths:
                    try:
                        if config_path in zip_file.namelist():
                            config_content = zip_file.read(config_path)
                            config_data = json.loads(config_content.decode('utf-8'))
                            logger.info(f"Found config.json at {config_path}")
                            return config_data
                    except (KeyError, json.JSONDecodeError) as e:
                        logger.debug(f"Failed to read {config_path}: {e}")
                        continue

        # Try to get from s3_prefix (unzipped files)
        if artifact.get("s3_prefix"):
            s3_prefix = artifact["s3_prefix"]
            logger.info(f"Extracting config.json from storage prefix: {s3_prefix}")

            # Try common paths
            config_paths = [
                f"{s3_prefix}/config.json",
                f"{s3_prefix}/model/config.json",
                f"{s3_prefix}/pytorch_model/config.json",
            ]

            for config_path in config_paths:
                try:
                    if storage_adapter.object_exists(config_path):
                        config_content = storage_adapter.get_from_storage(config_path)
                        config_data = json.loads(config_content.decode('utf-8'))
                        logger.info(f"Found config.json at {config_path}")
                        return config_data
                except (json.JSONDecodeError, Exception) as e:
                    logger.debug(f"Failed to read {config_path}: {e}")
                    continue

        logger.warning(f"No config.json found for artifact {artifact.get('id')}")
        return None

    except Exception as e:
        logger.error(f"Failed to extract config.json: {e}", exc_info=True)
        return None


def parse_lineage_from_config(config: Dict, artifact_id: int, artifact_name: str) \
 -> Tuple[List[ArtifactLineageNode], List[ArtifactLineageEdge]]:
    """
    Parse lineage information from config.json

    Args:
        config: Parsed config.json dictionary
        artifact_id: Current artifact ID
        artifact_name: Current artifact name

    Returns:
        Tuple of (nodes, edges) for the lineage graph
    """
    nodes = []
    edges = []

    # Add current artifact as a node
    nodes.append(ArtifactLineageNode(
        artifact_id=artifact_id,
        name=artifact_name,
        source="config_json"
    ))

    # Common fields in config.json that indicate parent models/datasets
    parent_fields = [
        'base_model', 'base_model_name', 'parent_model',
        'pretrained_model', 'pretrained_model_name',
        'fine_tuned_from', 'fine_tuned_from_model',
        'training_dataset', 'dataset', 'train_dataset',
        'validation_dataset', 'eval_dataset',
        '_name_or_path',  # HuggingFace transformers often use this
    ]

    # Look for parent references in config
    found_fields = []
    for field in parent_fields:
        if field in config:
            parent_value = config[field]
            found_fields.append(f"{field}={parent_value}")
            if isinstance(parent_value, str) and parent_value.strip():
                logger.debug(
                    f"Found potential parent reference: {field}='{parent_value}' "
                    f"for artifact {artifact_id}"
                )
                # Try to find parent artifact in database
                parent_artifact = find_artifact_by_name(parent_value)
                if parent_artifact:
                    parent_id = parent_artifact['id']
                    parent_name = parent_artifact['name']

                    # Add parent node if not already added
                    if not any(n.artifact_id == parent_id for n in nodes):
                        nodes.append(ArtifactLineageNode(
                            artifact_id=parent_id,
                            name=parent_name,
                            source="config_json"
                        ))

                    # Determine relationship type
                    relationship = "fine_tuning_dataset" if \
                                   "dataset" in field.lower() else "parent_model"

                    # Add edge (parent -> current)
                    edges.append(ArtifactLineageEdge(
                        from_node_artifact_id=parent_id,
                        to_node_artifact_id=artifact_id,
                        relationship=relationship
                    ))
                    logger.info(
                        f"Found parent relationship: {parent_name} (id={parent_id}) -> "
                        f"{artifact_name} (id={artifact_id}) via field '{field}'"
                    )
                else:
                    logger.debug(
                        f"Parent reference '{parent_value}' from field '{field}' "
                        f"not found in database for artifact {artifact_id}"
                    )

    if found_fields:
        logger.info(
            f"Checked {len(found_fields)} potential parent fields for artifact {artifact_id}: "
            f"{', '.join(found_fields[:5])}"  # Log first 5
        )
    else:
        logger.info(
            f"No parent reference fields found in config.json for artifact {artifact_id}"
        )

    # Check for nested structures (e.g., model.config, training_args)
    if 'model' in config and isinstance(config['model'], dict):
        model_config = config['model']
        for field in parent_fields:
            if field in model_config:
                parent_value = model_config[field]
                if isinstance(parent_value, str) and parent_value.strip():
                    parent_artifact = find_artifact_by_name(parent_value)
                    if parent_artifact:
                        parent_id = parent_artifact['id']
                        parent_name = parent_artifact['name']

                        if not any(n.artifact_id == parent_id for n in nodes):
                            nodes.append(ArtifactLineageNode(
                                artifact_id=parent_id,
                                name=parent_name,
                                source="config_json"
                            ))

                        relationship = "fine_tuning_dataset" if \
                                       "dataset" in field.lower() else "parent_model"
                        edges.append(ArtifactLineageEdge(
                            from_node_artifact_id=parent_id,
                            to_node_artifact_id=artifact_id,
                            relationship=relationship
                        ))

    return nodes, edges


def find_artifact_by_name(name: str) -> Optional[Dict]:
    """
    Find artifact in database by name (fuzzy match)

    Args:
        name: Artifact name to search for

    Returns:
        Artifact dictionary or None if not found
    """
    try:
        with get_db() as conn:
            cursor = conn.cursor()

            # Try exact match first
            cursor.execute(
                "SELECT id, name, type FROM artifacts WHERE name = ? LIMIT 1",
                (name,)
            )
            row = cursor.fetchone()
            if row:
                return {
                    "id": row[0],
                    "name": row[1],
                    "type": row[2]
                }

            # Try partial match (name contains search term)
            cursor.execute(
                "SELECT id, name, type FROM artifacts WHERE name LIKE ? LIMIT 1",
                (f"%{name}%",)
            )
            row = cursor.fetchone()
            if row:
                return {
                    "id": row[0],
                    "name": row[1],
                    "type": row[2]
                }

            return None

    except Exception as e:
        logger.error(f"Failed to find artifact by name '{name}': {e}")
        return None


async def save_lineage_to_db(artifact_id: int, edges: List[ArtifactLineageEdge]) -> None:
    """
    Save lineage relationships to database

    Args:
        artifact_id: Current artifact ID
        edges: List of lineage edges
    """
    try:
        with get_db() as conn:
            cursor = conn.cursor()

            # Delete existing lineage for this artifact
            cursor.execute(
                "DELETE FROM lineage WHERE from_artifact_id = ? OR to_artifact_id = ?",
                (artifact_id, artifact_id)
            )

            # Insert new lineage relationships
            for edge in edges:
                cursor.execute(
                    """
                    INSERT OR REPLACE INTO lineage (
                        from_artifact_id, to_artifact_id, relationship, source
                    ) VALUES (?, ?, ?, ?)
                    """,
                    (edge.from_node_artifact_id, edge.to_node_artifact_id,
                     edge.relationship, "config_json")
                )

            conn.commit()
            logger.info(f"Saved {len(edges)} lineage relationships for artifact {artifact_id}")

    except Exception as e:
        logger.error(f"Failed to save lineage to database: {e}", exc_info=True)
        raise


async def get_lineage_from_db(artifact_id: int) -> ArtifactLineageGraph:
    """
    Get lineage graph from database

    Args:
        artifact_id: Artifact ID

    Returns:
        ArtifactLineageGraph with nodes and edges
    """
    try:
        with get_db() as conn:
            cursor = conn.cursor()

            # Get all lineage relationships involving this artifact
            cursor.execute(
                """
                SELECT DISTINCT
                    l.from_artifact_id, l.to_artifact_id, l.relationship, l.source,
                    a1.name as from_name, a2.name as to_name
                FROM lineage l
                LEFT JOIN artifacts a1 ON l.from_artifact_id = a1.id
                LEFT JOIN artifacts a2 ON l.to_artifact_id = a2.id
                WHERE l.from_artifact_id = ? OR l.to_artifact_id = ?
                """,
                (artifact_id, artifact_id)
            )

            rows = cursor.fetchall()

            nodes = []
            edges = []
            seen_node_ids = set()

            for row in rows:
                from_id, to_id, relationship, source, from_name, to_name = row

                # Add nodes
                if from_id and from_id not in seen_node_ids:
                    nodes.append(ArtifactLineageNode(
                        artifact_id=from_id,
                        name=from_name or f"artifact_{from_id}",
                        source=source or "database"
                    ))
                    seen_node_ids.add(from_id)

                if to_id and to_id not in seen_node_ids:
                    nodes.append(ArtifactLineageNode(
                        artifact_id=to_id,
                        name=to_name or f"artifact_{to_id}",
                        source=source or "database"
                    ))
                    seen_node_ids.add(to_id)

                # Add edge
                if from_id and to_id:
                    edges.append(ArtifactLineageEdge(
                        from_node_artifact_id=from_id,
                        to_node_artifact_id=to_id,
                        relationship=relationship
                    ))

            # If no lineage found, at least include the artifact itself
            if not nodes:
                cursor.execute(
                    "SELECT id, name FROM artifacts WHERE id = ?",
                    (artifact_id,)
                )
                row = cursor.fetchone()
                if row:
                    nodes.append(ArtifactLineageNode(
                        artifact_id=row[0],
                        name=row[1],
                        source="database"
                    ))

            # Calculate Treescore from lineage edges
            treescore = await calculate_treescore_from_lineage(
                artifact_id, edges
            )

            return ArtifactLineageGraph(
                nodes=nodes, edges=edges, treescore=treescore
            )

    except Exception as e:
        logger.error(f"Failed to get lineage from database: {e}", exc_info=True)
        raise


async def calculate_treescore_from_lineage(
    artifact_id: int, edges: List[ArtifactLineageEdge]
) -> float:
    """
    Calculate Treescore from lineage graph.

    Treescore is the average NetScore of all parent models in the lineage.
    For base models (no parents), returns 0.7.

    Args:
        artifact_id: Current artifact ID
        edges: List of lineage edges

    Returns:
        Treescore value (0.0 to 1.0)
    """
    from .artifact_service import get_rating

    # Find all parent model IDs (nodes that point TO this artifact)
    parent_model_ids = []
    for edge in edges:
        if edge.to_node_artifact_id == artifact_id:
            # This edge points to our artifact, so from_node is a parent
            parent_model_ids.append(edge.from_node_artifact_id)

    # Filter to only model parents (exclude datasets)
    parent_models = []
    for parent_id in parent_model_ids:
        try:
            with get_db() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT type FROM artifacts WHERE id = ?",
                    (parent_id,)
                )
                row = cursor.fetchone()
                if row and row[0].upper() == "MODEL":
                    parent_models.append(parent_id)
        except Exception as e:
            logger.warning(
                f"Failed to check parent artifact {parent_id} type: {e}"
            )
            continue

    # If no parent models, this is a base model - return 0.7
    if not parent_models:
        logger.info(
            f"Artifact {artifact_id} has no parent models, "
            "returning base model Treescore 0.7"
        )
        return 0.7

    # Get NetScores for all parent models
    parent_scores = []
    for parent_id in parent_models:
        try:
            rating = await get_rating(parent_id)
            if rating and rating.get("net_score") is not None:
                net_score = float(rating["net_score"])
                if net_score >= 0.0:  # Valid score
                    parent_scores.append(net_score)
                    logger.debug(
                        f"Parent model {parent_id} NetScore: {net_score:.3f}"
                    )
        except Exception as e:
            logger.warning(
                f"Failed to get rating for parent model {parent_id}: {e}"
            )
            continue

    # If no valid parent scores found, return 0.7 (base model default)
    if not parent_scores:
        logger.info(
            f"No valid parent model scores found for artifact {artifact_id}, "
            "returning base model Treescore 0.7"
        )
        return 0.7

    # Calculate average of parent NetScores
    avg_score = sum(parent_scores) / len(parent_scores)
    treescore = min(1.0, max(0.0, avg_score))  # Clamp to [0.0, 1.0]

    logger.info(
        f"Calculated Treescore for artifact {artifact_id}: {treescore:.3f} "
        f"(from {len(parent_scores)} parent models)"
    )

    return treescore


async def build_lineage_graph(artifact_id: int) -> ArtifactLineageGraph:
    """
    Build lineage graph for an artifact

    This function:
    1. Gets the artifact from database
    2. Extracts config.json from storage
    3. Parses lineage information
    4. Saves to database
    5. Returns the graph

    Args:
        artifact_id: Artifact ID

    Returns:
        ArtifactLineageGraph
    """
    from .artifact_service import get_artifact_by_id

    # Get artifact
    artifact = await get_artifact_by_id(artifact_id)
    if not artifact:
        raise ValueError(f"Artifact {artifact_id} not found")

    if artifact['type'] != 'model':
        raise ValueError(f"Lineage only supported for models, got {artifact['type']}")

    # Try to get existing lineage from database first
    existing_lineage = await get_lineage_from_db(artifact_id)
    if existing_lineage.edges or existing_lineage.nodes:
        logger.info(
            f"Using existing lineage from database for artifact {artifact_id}, "
            f"treescore: {existing_lineage.treescore}"
        )
        # Ensure treescore is calculated (in case it wasn't before)
        if existing_lineage.treescore is None:
            logger.info(f"Recalculating treescore for artifact {artifact_id}")
            existing_lineage.treescore = await calculate_treescore_from_lineage(
                artifact_id, existing_lineage.edges
            )
        return existing_lineage

    # Extract config.json
    config = await extract_config_json(artifact)
    if not config:
        logger.warning(
            f"No config.json found for artifact {artifact_id}, "
            "returning empty graph"
        )
        # Return graph with just the artifact itself (base model)
        treescore = 0.7  # Base model default
        return ArtifactLineageGraph(
            nodes=[ArtifactLineageNode(
                artifact_id=artifact_id,
                name=artifact['name'],
                source="database"
            )],
            edges=[],
            treescore=treescore
        )

    # Log config.json contents for debugging
    logger.info(
        f"Extracted config.json for artifact {artifact_id}: "
        f"keys={list(config.keys())[:10]}"  # Log first 10 keys
    )

    # Parse lineage
    nodes, edges = parse_lineage_from_config(
        config, artifact_id, artifact['name']
    )
    
    logger.info(
        f"Parsed lineage for artifact {artifact_id}: "
        f"{len(nodes)} nodes, {len(edges)} edges"
    )
    
    if not edges:
        logger.info(
            f"No parent relationships found in config.json for artifact {artifact_id}. "
            "This is a base model with no lineage connections."
        )

    # Save to database
    if edges:
        await save_lineage_to_db(artifact_id, edges)

    # Calculate Treescore from lineage
    treescore = await calculate_treescore_from_lineage(artifact_id, edges)

    return ArtifactLineageGraph(
        nodes=nodes, edges=edges, treescore=treescore
    )
