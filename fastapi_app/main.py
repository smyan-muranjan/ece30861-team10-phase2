"""
FastAPI Main Application
ECE 461 - Trustworthy Model Registry
"""

import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING

import boto3
from watchtower import CloudWatchLogHandler

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

if TYPE_CHECKING:
    from fastapi_app.api import artifacts, authentication, health, reset, tracks
    from fastapi_app.database import init_db
else:
    try:
        from fastapi_app.api import artifacts, authentication, health, reset, tracks
        from fastapi_app.database import init_db
    except ImportError:
        try:
            # Try relative imports (when running as module)
            from .api import artifacts, authentication, health, tracks
            from .database import init_db
        except ImportError:
            # Try direct imports (when running from fastapi_app directory)
            import sys

            # Add parent directory to path if running directly
            parent_dir = Path(__file__).parent.parent
            if str(parent_dir) not in sys.path:
                sys.path.insert(0, str(parent_dir))
            try:
                from fastapi_app.api import (
                    artifacts,
                    authentication,
                    health,
                    reset,
                    tracks,
                )
                from fastapi_app.database import init_db
            except ImportError:
                # Last resort: direct imports from current directory
                from database import init_db

                from api import artifacts, authentication, health, reset, tracks

# Load environment variables from .env file
load_dotenv()


# Configure logging
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Add CloudWatch logging if configured
AWS_REGION = os.environ.get("AWS_REGION", "us-east-1")
LOG_GROUP_NAME = os.environ.get("AWS_LOG_GROUP", "fastapi-app-logs")
LOG_STREAM_NAME = os.environ.get("AWS_LOG_STREAM", "app-stream")
ENABLE_CLOUDWATCH = os.environ.get("ENABLE_CLOUDWATCH", "false").lower() == "true"

if ENABLE_CLOUDWATCH:
    try:
        boto3_session = boto3.Session(region_name=AWS_REGION)
        boto3_client = boto3_session.client("logs")
        cw_handler = CloudWatchLogHandler(
            log_group_name=LOG_GROUP_NAME,
            log_stream_name=LOG_STREAM_NAME,
            boto3_client=boto3_client,
        )
        # Add to root logger to capture all logs
        root_logger = logging.getLogger()
        root_logger.addHandler(cw_handler)
        
        logger.info(f"CloudWatch logging enabled: Group={LOG_GROUP_NAME}, Stream={LOG_STREAM_NAME}")
    except Exception as e:
        logger.error(f"Failed to setup CloudWatch logging: {e}")

# Log storage mode
USE_LOCAL_STORAGE = os.environ.get(
    "USE_LOCAL_STORAGE", "false").lower() == "true"
storage_mode = "LOCAL STORAGE" if USE_LOCAL_STORAGE else "S3"
storage_location = (
    os.environ.get("LOCAL_STORAGE_DIR", "./local_storage")
    if USE_LOCAL_STORAGE
    else f"s3://{os.environ.get('AWS_BUCKET', 'ece461-p2-registry')}"
)
logger.info(f"🗄️  Storage Mode: {storage_mode} at {storage_location}")

# Initialize FastAPI app
app = FastAPI(
    title="ECE 461 - Trustworthy Model Registry",
    version="3.4.3",
    description="API for ECE 461/Fall 2025/Project Phase 2: A Trustworthy Model Registry",
)

# CORS middleware (for local development and if frontend is separate)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # TODO: Restrict in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API routers (must be before catch-all route)
app.include_router(health.router, tags=["Health"])
app.include_router(artifacts.router, tags=["Artifacts"])
app.include_router(authentication.router, tags=["Authentication"])
app.include_router(tracks.router, tags=["Tracks"])
app.include_router(reset.router, tags=["Reset"])


# Initialize database on startup
@app.on_event("startup")
async def startup_event():
    logger.info("Starting up FastAPI application...")
    init_db()
    logger.info("Database initialized")


# Serve React frontend static files
frontend_build = Path(__file__).parent.parent / "frontend" / "build"
if frontend_build.exists():
    static_dir = frontend_build / "static"
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
        logger.info(f"Serving static files from {static_dir}")

    logger.info(f"Frontend will be served from {frontend_build}")
else:
    logger.warning(f" Frontend build not found at {frontend_build}")


# Root endpoint - serve frontend if built, otherwise return API info
@app.get("/")
async def root():
    if frontend_build.exists():
        index_file = frontend_build / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))

    return {
        "message": "ECE 461 Trustworthy Model Registry API",
        "version": "3.4.3",
        "docs": "/docs",
        "health": "/health",
    }


# Serve React app for all non-API routes (must be last route)
# This catch-all route handles client-side routing
if frontend_build.exists():
    @app.get("/{full_path:path}")
    async def serve_frontend(full_path: str):
        # Don't serve frontend for API routes (these should be handled by routers above)
        api_paths = (
            "artifact", "artifacts", "health", "reset", "authenticate",
            "tracks", "docs", "redoc", "openapi.json", "api", "static"
        )
        if any(full_path.startswith(path) for path in api_paths):
            return {"error": "Not found"}

        # Serve index.html for all other routes (React Router handles routing)
        index_file = frontend_build / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return {"error": "Frontend not built. Run 'npm run build' in frontend directory."}

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
