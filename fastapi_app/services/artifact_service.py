"""
Artifact Service
Database operations for artifacts using SQLite
"""
import sys
import os
import logging
import json
from typing import Dict, List, Optional, Tuple
from datetime import datetime

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import get_db

logger = logging.getLogger(__name__)


async def create_artifact(
    url: str,
    category: str,
    name: str,
    version: str,
    s3_prefix: Optional[str] = None,
    zip_key: Optional[str] = None,
    content_size_bytes: Optional[int] = None,
    file_count: Optional[int] = None,
    uploaded_keys: Optional[List[str]] = None
) -> int:
    """
    Create a new artifact entry in the database
    
    Args:
        url: Original artifact URL
        category: Artifact type (model, dataset, code)
        name: Artifact name
        version: Version identifier (e.g., 'hf', 'git', or version number)
        s3_prefix: S3 prefix where files are stored
        zip_key: S3 key for the ZIP file
        content_size_bytes: Total size in bytes
        file_count: Number of files uploaded
        uploaded_keys: List of S3 keys uploaded
        
    Returns:
        Artifact ID (primary key)
    """
    try:
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute("""
                INSERT INTO artifacts (
                    name, version, type, url, s3_prefix, zip_key,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """, (name, version, category.lower(), url, s3_prefix, zip_key))
            
            artifact_id = cursor.lastrowid
            conn.commit()
            
            logger.info(f"Created artifact {artifact_id}: {category}/{name}/{version}")
            return artifact_id
            
    except Exception as e:
        logger.error(f"Failed to create artifact: {e}", exc_info=True)
        raise


async def get_artifact_by_id(artifact_id: int) -> Optional[Dict]:
    """
    Get artifact by ID
    
    Args:
        artifact_id: Artifact ID
        
    Returns:
        Dictionary with artifact data, or None if not found
    """
    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, name, version, type, url, s3_prefix, zip_key, js_program,
                       created_at, updated_at
                FROM artifacts
                WHERE id = ?
            """, (artifact_id,))
            
            row = cursor.fetchone()
            if not row:
                return None
            
            return {
                'id': row[0],
                'name': row[1],
                'version': row[2],
                'type': row[3],
                'url': row[4],
                's3_prefix': row[5],
                'zip_key': row[6],
                'js_program': row[7],
                'created_at': row[8],
                'updated_at': row[9]
            }
            
    except Exception as e:
        logger.error(f"Failed to get artifact {artifact_id}: {e}", exc_info=True)
        raise


async def save_rating(artifact_id: int, scores: Dict[str, float], net_score: float):
    """
    Save rating scores for an artifact
    
    Args:
        artifact_id: Artifact ID
        scores: Dictionary of metric scores
        net_score: Overall net score
    """
    try:
        with get_db() as conn:
            cursor = conn.cursor()
            
            cursor.execute("""
                INSERT OR REPLACE INTO ratings (
                    artifact_id, bus_factor, correctness, ramp_up,
                    responsive_maintainer, license_score, good_pinning_practice,
                    pull_request, net_score, reproducibility, reviewedness, tree_score,
                    computed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (
                artifact_id,
                scores.get('BusFactor', 0.0),
                scores.get('Correctness', 0.0),
                scores.get('RampUp', 0.0),
                scores.get('ResponsiveMaintainer', 0.0),
                scores.get('LicenseScore', 0.0),
                scores.get('GoodPinningPractice', 0.0),
                scores.get('PullRequest', 0.0),
                net_score,
                scores.get('Reproducibility', 0.0),
                scores.get('Reviewedness', -1.0),  # -1 if no GitHub
                scores.get('TreeScore', 0.0)
            ))
            
            conn.commit()
            logger.info(f"Saved rating for artifact {artifact_id}, net_score={net_score:.3f}")
            
    except Exception as e:
        logger.error(f"Failed to save rating: {e}", exc_info=True)
        raise


async def get_rating(artifact_id: int) -> Optional[Dict]:
    """
    Get rating for an artifact
    
    Args:
        artifact_id: Artifact ID
        
    Returns:
        Dictionary with rating scores, or None if not rated
    """
    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT bus_factor, correctness, ramp_up, responsive_maintainer,
                       license_score, good_pinning_practice, pull_request, net_score,
                       reproducibility, reviewedness, tree_score, computed_at
                FROM ratings
                WHERE artifact_id = ?
            """, (artifact_id,))
            
            row = cursor.fetchone()
            if not row:
                return None
            
            return {
                'BusFactor': row[0],
                'Correctness': row[1],
                'RampUp': row[2],
                'ResponsiveMaintainer': row[3],
                'LicenseScore': row[4],
                'GoodPinningPractice': row[5],
                'PullRequest': row[6],
                'NetScore': row[7],
                'Reproducibility': row[8],
                'Reviewedness': row[9],
                'TreeScore': row[10],
                'computed_at': row[11]
            }
            
    except Exception as e:
        logger.error(f"Failed to get rating: {e}", exc_info=True)
        raise


async def delete_artifact(artifact_id: int) -> bool:
    """
    Delete an artifact
    
    Args:
        artifact_id: Artifact ID
        
    Returns:
        True if deleted, False if not found
    """
    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM artifacts WHERE id = ?", (artifact_id,))
            conn.commit()
            
            if cursor.rowcount > 0:
                logger.info(f"Deleted artifact {artifact_id}")
                return True
            return False
            
    except Exception as e:
        logger.error(f"Failed to delete artifact: {e}", exc_info=True)
        raise


async def check_artifact_exists(name: str, version: str, type_: str) -> Optional[int]:
    """
    Check if artifact with same name/version/type exists
    
    Args:
        name: Artifact name
        version: Artifact version
        type_: Artifact type
        
    Returns:
        Artifact ID if exists, None otherwise
    """
    try:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id FROM artifacts
                WHERE name = ? AND version = ? AND type = ?
            """, (name, version, type_.lower()))
            
            row = cursor.fetchone()
            return row[0] if row else None
            
    except Exception as e:
        logger.error(f"Failed to check artifact existence: {e}", exc_info=True)
        raise
