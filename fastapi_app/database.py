"""
Database initialization and models
Using SQLite for simplicity (can be easily migrated to PostgreSQL/MySQL if needed)
"""

import logging
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

logger = logging.getLogger(__name__)

# Database configuration
DB_DIR = os.environ.get("DB_DIR", "./data")
DB_PATH = os.path.join(DB_DIR, "registry.db")


def get_db_path() -> str:
    """Get the database file path"""
    Path(DB_DIR).mkdir(parents=True, exist_ok=True)
    return DB_PATH


@contextmanager
def get_db():
    """
    Context manager for database connections
    Usage:
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(...)
            conn.commit()
    """

    conn = sqlite3.connect(
        get_db_path(), timeout=30.0
    )  # Increase timeout for concurrency
    conn.row_factory = sqlite3.Row  # Return dict-like rows

    # Enable Write-Ahead Logging (WAL) for better concurrency
    conn.execute("PRAGMA journal_mode=WAL")

    try:
        yield conn
    finally:
        conn.close()


def init_db():
    """Initialize database schema"""
    logger.info(f"Initializing database at {get_db_path()}")

    with get_db() as conn:
        cursor = conn.cursor()

        # Artifacts table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS artifacts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                version TEXT,
                type TEXT NOT NULL CHECK(type IN ('model', 'dataset', 'code')),
                url TEXT NOT NULL,
                s3_prefix TEXT,
                zip_key TEXT,
                js_program TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(name, version, type, url)
            )
        """)

        # Ratings table (for model artifacts)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ratings (
                artifact_id INTEGER PRIMARY KEY,
                name TEXT,
                category TEXT,
                net_score REAL,
                net_score_latency REAL,
                ramp_up_time REAL,
                ramp_up_time_latency REAL,
                bus_factor REAL,
                bus_factor_latency REAL,
                performance_claims REAL,
                performance_claims_latency REAL,
                license REAL,
                license_latency REAL,
                dataset_and_code_score REAL,
                dataset_and_code_score_latency REAL,
                dataset_quality REAL,
                dataset_quality_latency REAL,
                code_quality REAL,
                code_quality_latency REAL,
                reproducibility REAL,
                reproducibility_latency REAL,
                reviewedness REAL,
                reviewedness_latency REAL,
                tree_score REAL,
                tree_score_latency REAL,
                size_score_json TEXT,
                size_score_latency REAL,
                computed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (artifact_id) REFERENCES artifacts(id) ON DELETE CASCADE
            )
        """)

        # Users table (for authentication track)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                is_admin BOOLEAN DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Auth tokens table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS auth_tokens (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                expires_at TIMESTAMP NOT NULL,
                interaction_count INTEGER DEFAULT 0,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """)

        # Audit log table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            artifact_id INTEGER NOT NULL,
            action TEXT NOT NULL CHECK(
                action IN ('CREATE', 'UPDATE', 'DOWNLOAD', 'RATE', 'DELETE')
            ),
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
            FOREIGN KEY (artifact_id) REFERENCES artifacts(id) ON DELETE CASCADE
            )
        """)

        # Lineage table (parent-child relationships)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS lineage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                from_artifact_id INTEGER NOT NULL,
                to_artifact_id INTEGER NOT NULL,
                relationship TEXT NOT NULL,
                source TEXT NOT NULL,
                FOREIGN KEY (from_artifact_id) REFERENCES artifacts(id) ON DELETE CASCADE,
                FOREIGN KEY (to_artifact_id) REFERENCES artifacts(id) ON DELETE CASCADE,
                UNIQUE(from_artifact_id, to_artifact_id, relationship)
            )
        """)

        # Create indexes for common queries
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_artifacts_name ON artifacts(name)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_artifacts_type ON artifacts(type)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_audit_artifact ON audit_log(artifact_id)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_log(user_id)"
        )
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_tokens_expiry ON auth_tokens(expires_at)"
        )

        conn.commit()

        # Insert default admin user if not exists
        cursor.execute(
            "SELECT COUNT(*) FROM users WHERE username = ?",
            ("ece30861defaultadminuser",),
        )
        if cursor.fetchone()[0] == 0:
            # Hash the default password (in production, use proper password hashing)
            import hashlib

            password = "correcthorsebatterystaple123(!__+@**(A;DROP TABLE packages"
            password_hash = hashlib.sha256(password.encode()).hexdigest()

            cursor.execute(
                "INSERT INTO users (username, password_hash, is_admin) VALUES (?, ?, ?)",
                ("ece30861defaultadminuser", password_hash, 1),
            )
            conn.commit()
            logger.info("Created default admin user")

    logger.info("Database initialization complete")


def reset_db():
    """Reset database to default state (for /reset endpoint)"""
    logger.info("Resetting database to default state")

    with get_db() as conn:
        cursor = conn.cursor()

        # Clear all tables
        cursor.execute("DELETE FROM audit_log")
        cursor.execute("DELETE FROM lineage")
        cursor.execute("DELETE FROM ratings")
        cursor.execute("DELETE FROM artifacts")
        cursor.execute("DELETE FROM auth_tokens")
        cursor.execute("DELETE FROM users")

        # Reset autoincrement counters
        cursor.execute("DELETE FROM sqlite_sequence")

        conn.commit()

        # Re-insert default admin user
        import hashlib

        password = "correcthorsebatterystaple123(!__+@**(A;DROP TABLE packages"
        password_hash = hashlib.sha256(password.encode()).hexdigest()

        cursor.execute(
            "INSERT INTO users (username, password_hash, is_admin) VALUES (?, ?, ?)",
            ("ece30861defaultadminuser", password_hash, 1),
        )
        conn.commit()

    logger.info("Database reset complete")
