"""
Lineage Service
Extracts and builds lineage graphs from artifact README.md metadata
"""

import logging
import os
from typing import Dict, List, Optional, Tuple

DB_TYPE = os.environ.get("DB_TYPE", "sqlite").lower()

import yaml  # type: ignore

from ..database import get_db
from ..models import ArtifactLineageEdge, ArtifactLineageGraph, ArtifactLineageNode
from . import storage_adapter

logger = logging.getLogger(__name__)


async def extract_metadata_from_readme(
    artifact: Dict, readme_content: Optional[str] = None
) -> Optional[Dict]:
    """
    Extract metadata from README.md in stored artifact

    Args:
        artifact: Artifact dictionary with s3_prefix or zip_key
        readme_content: Optional pre-fetched README content

    Returns:
        Parsed metadata dictionary, or None if not found
    """
    # Use provided content if available
    if not readme_content:
        # Try to get from s3_prefix (unzipped files)
        if artifact.get("s3_prefix"):
            s3_prefix = artifact["s3_prefix"]
        logger.info(f"Extracting README.md from storage prefix: {s3_prefix}")

        try:
            # List all objects in the prefix to find README case-insensitively
            objects = await storage_adapter.list_objects(s3_prefix)

            readme_key = None
            # Look for README.md or readme.md
            for obj in objects:
                key = obj.get("Key", "")
                filename = key.split("/")[-1]
                if filename.lower() == "readme.md":
                    readme_key = key
                    break

            if readme_key:
                logger.info(f"Found README at {readme_key}")
                content_bytes = storage_adapter.get_from_storage(readme_key)
                readme_content = content_bytes.decode("utf-8")
            else:
                logger.warning(f"No README.md found in {s3_prefix}")

        except Exception as e:
            logger.warning(f"Failed to extract README from {s3_prefix}: {e}")

    if not readme_content:
        logger.warning(f"No README.md found for artifact {artifact.get('id')}")
        return None

    # Parse YAML frontmatter
    # Frontmatter is between two "---" lines at the start of the file
    if readme_content.startswith("---"):
        try:
            # Find the second "---"
            end_idx = readme_content.find("---", 3)
            if end_idx != -1:
                yaml_content = readme_content[3:end_idx]
                metadata = yaml.safe_load(yaml_content)
                if isinstance(metadata, dict):
                    return metadata
        except yaml.YAMLError as e:
            logger.warning(f"Failed to parse YAML frontmatter: {e}")

    logger.warning(
        f"No valid YAML frontmatter found in README.md for artifact {artifact.get('id')}"
    )
    return None


def parse_lineage_from_metadata(
    metadata: Dict, artifact_id: int, artifact_name: str
) -> Tuple[List[ArtifactLineageNode], List[ArtifactLineageEdge]]:
    """
    Parse lineage information from metadata

    Args:
        metadata: Parsed metadata dictionary
        artifact_id: Current artifact ID
        artifact_name: Current artifact name

    Returns:
        Tuple of (nodes, edges) for the lineage graph
    """
    nodes = []
    edges = []

    # Add current artifact as a node
    nodes.append(
        ArtifactLineageNode(
            artifact_id=artifact_id, name=artifact_name, source="readme_metadata"
        )
    )

    # Common fields in metadata that indicate parent models/datasets
    parent_fields = [
        'base_model', 'base_model_name', 'parent_model',
        'pretrained_model', 'pretrained_model_name',
        'fine_tuned_from', 'fine_tuned_from_model',
        'training_dataset', 'dataset', 'train_dataset',
        'validation_dataset', 'eval_dataset',
        '_name_or_path',  # HuggingFace transformers often use this
    ]

    # Collect all parent references from metadata
    parent_references = []
    found_fields = []
    
    for field in parent_fields:
        if field in metadata:
            parent_value = metadata[field]
            found_fields.append(f"{field}={parent_value}")
            
            # Handle list of models (e.g. for merges) or single string
            if isinstance(parent_value, str) and parent_value.strip():
                parent_references.append((field, parent_value))
            elif isinstance(parent_value, list):
                for item in parent_value:
                    if isinstance(item, str) and item.strip():
                        parent_references.append((field, item))

    # Process each parent reference
    for field, model_name in parent_references:
        logger.debug(
            f"Found potential parent reference: {field}='{model_name}' "
            f"for artifact {artifact_id}"
        )
        
        # Try to find parent artifact in database
        parent_artifact = find_artifact_by_name(model_name)
        
        if parent_artifact:
            parent_id = parent_artifact["id"]
            parent_name = parent_artifact["name"]
            
            # Add parent node if not already added
            if not any(n.artifact_id == parent_id for n in nodes):
                nodes.append(
                    ArtifactLineageNode(
                        artifact_id=parent_id,
                        name=parent_name,
                        source="readme_metadata",
                    )
                )
            
            # Add edge (parent -> current)
            relationship = "base_model" if "model" in field.lower() else field
            edges.append(
                ArtifactLineageEdge(
                    from_node_artifact_id=parent_id,
                    to_node_artifact_id=artifact_id,
                    relationship=relationship,
                )
            )
            logger.info(
                f"Found parent relationship: {parent_name} (id={parent_id}) -> "
                f"{artifact_name} (id={artifact_id}) via field '{field}'"
            )
        else:
            logger.debug(
                f"Parent reference '{model_name}' from field '{field}' "
                f"not found in database for artifact {artifact_id}"
            )

    if found_fields:
        logger.info(
            f"Checked {len(found_fields)} potential parent fields for artifact {artifact_id}: "
            f"{', '.join(found_fields[:5])}"  # Log first 5
        )
    else:
        logger.info(
            f"No parent reference fields found in metadata for artifact {artifact_id}"
        )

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
                "SELECT id, name, type FROM artifacts WHERE name = ? LIMIT 1", (name,)
            )
            row = cursor.fetchone()
            if row:
                return {"id": row[0], "name": row[1], "type": row[2]}

            # Try partial match (name contains search term)
            cursor.execute(
                "SELECT id, name, type FROM artifacts WHERE name LIKE ? LIMIT 1",
                (f"%{name}%",),
            )
            row = cursor.fetchone()
            if row:
                return {"id": row[0], "name": row[1], "type": row[2]}

            # Try stripping organization prefix (e.g. "microsoft/resnet-50" -> "resnet-50")
            if "/" in name:
                short_name = name.split("/")[-1]
                logger.info(
                    f"Trying fallback search for '{short_name}' (derived from '{name}')"
                )

                # Try exact match with short name
                cursor.execute(
                    "SELECT id, name, type FROM artifacts WHERE name = ? LIMIT 1",
                    (short_name,),
                )
                row = cursor.fetchone()
                if row:
                    return {"id": row[0], "name": row[1], "type": row[2]}

                # Try partial match with short name
                cursor.execute(
                    "SELECT id, name, type FROM artifacts WHERE name LIKE ? LIMIT 1",
                    (f"%{short_name}%",),
                )
                row = cursor.fetchone()
                if row:
                    return {"id": row[0], "name": row[1], "type": row[2]}

            return None

    except Exception as e:
        logger.error(f"Failed to find artifact by name '{name}': {e}")
        return None


async def save_lineage_to_db(
    artifact_id: int, edges: List[ArtifactLineageEdge]
) -> None:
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
            # Only delete edges where this artifact is the child (to_artifact_id)
            # because those are the relationships defined in THIS artifact's metadata.
            # Edges where this artifact is the parent (from_artifact_id) are defined
            # in OTHER artifacts' metadata and should be preserved.
            cursor.execute(
                "DELETE FROM lineage WHERE to_artifact_id = ?", (artifact_id,)
            )

            # Insert new lineage relationships
            # Insert new lineage relationships
            for edge in edges:
                cursor.execute(
                    """
                    INSERT OR REPLACE INTO lineage (
                        from_artifact_id, to_artifact_id, relationship, source
                    ) VALUES (?, ?, ?, ?)
                    """,
                    (
                        edge.from_node_artifact_id,
                        edge.to_node_artifact_id,
                        edge.relationship,
                        "readme_metadata",
                    ),
                )

            conn.commit()
            logger.info(
                f"Saved {len(edges)} lineage relationships for artifact {artifact_id}"
            )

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
    if DB_TYPE == "dynamodb":
         # Lineage not supported in DynamoDB yet
         return ArtifactLineageGraph(nodes=[], edges=[], treescore=0.0)

    try:
        with get_db() as conn:
            cursor = conn.cursor()

            nodes: List[ArtifactLineageNode] = []
            edges: List[ArtifactLineageEdge] = []
            seen_node_ids = set()

            # Perform BFS to find all connected nodes and edges
            queue = [artifact_id]
            visited_ids = {artifact_id}

            while queue:
                current_id = queue.pop(0)

                # Get all edges connected to current_id
                cursor.execute(
                    """
                    SELECT
                        l.from_artifact_id, l.to_artifact_id, l.relationship, l.source,
                        a1.name as from_name, a2.name as to_name
                    FROM lineage l
                    LEFT JOIN artifacts a1 ON l.from_artifact_id = a1.id
                    LEFT JOIN artifacts a2 ON l.to_artifact_id = a2.id
                    WHERE l.from_artifact_id = ? OR l.to_artifact_id = ?
                    """,
                    (current_id, current_id),
                )

                rows = cursor.fetchall()

                for row in rows:
                    from_id, to_id, relationship, source, from_name, to_name = row

                    # Add nodes if not seen
                    if from_id and from_id not in seen_node_ids:
                        nodes.append(
                            ArtifactLineageNode(
                                artifact_id=from_id,
                                name=from_name or f"artifact_{from_id}",
                                source=source or "database",
                            )
                        )
                        seen_node_ids.add(from_id)
                        if from_id not in visited_ids:
                            visited_ids.add(from_id)
                            queue.append(from_id)

                    if to_id and to_id not in seen_node_ids:
                        nodes.append(
                            ArtifactLineageNode(
                                artifact_id=to_id,
                                name=to_name or f"artifact_{to_id}",
                                source=source or "database",
                            )
                        )
                        seen_node_ids.add(to_id)
                        if to_id not in visited_ids:
                            visited_ids.add(to_id)
                            queue.append(to_id)

                    # Add edge if not already added
                    # We need a unique key for edges to avoid duplicates
                    edge_exists = False
                    for e in edges:
                        if (
                            e.from_node_artifact_id == from_id
                            and e.to_node_artifact_id == to_id
                            and e.relationship == relationship
                        ):
                            edge_exists = True
                            break

                    if not edge_exists:
                        edges.append(
                            ArtifactLineageEdge(
                                from_node_artifact_id=from_id,
                                to_node_artifact_id=to_id,
                                relationship=relationship,
                            )
                        )

            # If no lineage found, at least include the artifact itself
            if not nodes:
                cursor.execute(
                    "SELECT id, name FROM artifacts WHERE id = ?", (artifact_id,)
                )
                row = cursor.fetchone()
                if row:
                    nodes.append(
                        ArtifactLineageNode(
                            artifact_id=row[0], name=row[1], source="database"
                        )
                    )

            # Sort nodes by artifact_id
            nodes.sort(key=lambda x: x.artifact_id)

            # Sort edges by source_artifact_id, then target_artifact_id
            edges.sort(key=lambda x: (x.from_node_artifact_id, x.to_node_artifact_id))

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


async def build_lineage_graph(
    artifact_id: int, readme_content: Optional[str] = None
) -> ArtifactLineageGraph:
    """
    Build lineage graph for an artifact

    This function:
    1. Gets the artifact from database
    2. Extracts metadata from README.md
    3. Parses lineage information
    4. Saves to database
    5. Returns the graph

    Args:
        artifact_id: Artifact ID
        readme_content: Optional pre-fetched README content

    Returns:
        ArtifactLineageGraph
    """
    if DB_TYPE == "dynamodb":
        logger.warning(f"Lineage graph generation skipped for artifact {artifact_id} (DynamoDB not supported)")
        return ArtifactLineageGraph(nodes=[], edges=[], treescore=0.0)

    try:
        # Get artifact from DB
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, name, type, s3_prefix, zip_key, url FROM artifacts WHERE id = ?",
                (artifact_id,),
            )
            row = cursor.fetchone()
            if not row:
                raise ValueError(f"Artifact {artifact_id} not found")

            artifact = {
                "id": row[0],
                "name": row[1],
                "type": row[2],
                "s3_prefix": row[3],
                "zip_key": row[4],
                "url": row[5],
            }

        if artifact["type"] != "model":
            raise ValueError(
                f"Lineage only supported for models, got {artifact['type']}"
            )

        # Extract metadata from README.md
        metadata = await extract_metadata_from_readme(artifact, readme_content)
        if not metadata:
            logger.warning(
                f"No metadata found for artifact {artifact_id}, returning graph from DB"
            )
            # Even if no metadata, we need to clear old edges where this artifact is child
            await save_lineage_to_db(artifact_id, [])
            return await get_lineage_from_db(artifact_id)

        # Parse lineage
        nodes, edges = parse_lineage_from_metadata(
            metadata, artifact_id, artifact["name"]
        )

        # Save to database
        if edges:
            await save_lineage_to_db(artifact_id, edges)
            logger.info(
                f"Saved {len(edges)} lineage relationships for artifact {artifact_id}"
            )
        else:
            # Clear existing edges if any
            await save_lineage_to_db(artifact_id, [])
            logger.info(f"Saved 0 lineage relationships for artifact {artifact_id}")

        return await get_lineage_from_db(artifact_id)

    except Exception as e:
        logger.error(f"Failed to build lineage graph: {e}", exc_info=True)
        # Return existing graph from DB as fallback
        return await get_lineage_from_db(artifact_id)
