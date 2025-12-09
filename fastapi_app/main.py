"""
FastAPI Main Application
ECE 461 - Trustworthy Model Registry
"""

import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING

import boto3
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from watchtower import CloudWatchLogHandler

if TYPE_CHECKING:
    from fastapi_app.api import (
        artifacts,
        authentication,
        health,
        performance_test,
        reset,
        tracks,
    )
    from fastapi_app.database import init_db
else:
    try:
        from fastapi_app.api import (
            artifacts,
            authentication,
            health,
            performance_test,
            reset,
            tracks,
        )
        from fastapi_app.database import init_db
    except ImportError:
        try:
            # Try relative imports (when running as module)
            from .api import artifacts, authentication, health, reset, tracks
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

        logger.info(
            f"CloudWatch logging enabled: Group={LOG_GROUP_NAME}, Stream={LOG_STREAM_NAME}"
        )
    except Exception as e:
        logger.error(f"Failed to setup CloudWatch logging: {e}")

# Log storage mode
USE_LOCAL_STORAGE = os.environ.get("USE_LOCAL_STORAGE", "false").lower() == "true"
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

# Metrics middleware (tracks API requests to CloudWatch)
if os.environ.get("USE_CLOUDWATCH", "false").lower() == "true":
    try:
        from fastapi_app.middleware.metrics_middleware import MetricsMiddleware

        app.add_middleware(MetricsMiddleware)
        logger.info("✅ CloudWatch metrics middleware enabled")
    except ImportError as e:
        logger.warning(f"Failed to load metrics middleware: {e}")


@app.middleware("http")
async def log_requests(request, call_next):
    """
    Middleware to log detailed request information for debugging.
    Logs: Method, URL, Query Params, Headers, and Body.
    """
    import json

    # Log basic request info
    logger.info(f"Incoming Request: {request.method} {request.url}")
    logger.info(f"Query Params: {request.query_params}")

    # Log headers (redact sensitive info)
    headers = dict(request.headers)
    if "x-authorization" in headers:
        headers["x-authorization"] = "[REDACTED]"
    logger.info(f"Headers: {json.dumps(headers, indent=2)}")

    # Log body
    try:
        body_bytes = await request.body()
        if body_bytes:
            try:
                # Try to decode as UTF-8
                body_str = body_bytes.decode("utf-8")
                # If it looks like JSON, pretty print it
                try:
                    json_body = json.loads(body_str)
                    logger.info(f"Body (JSON): {json.dumps(json_body, indent=2)}")
                except json.JSONDecodeError:
                    logger.info(f"Body (Text): {body_str}")
            except UnicodeDecodeError:
                logger.info(f"Body (Binary): {len(body_bytes)} bytes")
        else:
            logger.info("Body: <empty>")

        # Restore body for downstream handlers
        # We need to create a new async generator or use a custom stream
        # But FastAPI/Starlette allows us to just set the scope's stream
        # if we consumed it via request.body()
        # Actually, request.body() caches the result, so subsequent calls
        # to request.body() work.
        # However, the stream is consumed. We need to define a receive
        # function that returns the bytes.

        async def receive():
            return {"type": "http.request", "body": body_bytes, "more_body": False}

        request._receive = receive

    except Exception as e:
        logger.error(f"Failed to log request body: {e}")

    response = await call_next(request)
    return response


# Serve React frontend static files (define early so we can use it)
frontend_build = Path(__file__).parent.parent / "frontend" / "build"

# IMPORTANT: Register API routers FIRST so they take precedence over frontend routes
# This ensures API requests (from autograder, curl, etc.) go directly to the API handlers
app.include_router(health.router, tags=["Health"])
app.include_router(artifacts.router, tags=["Artifacts"])
app.include_router(authentication.router, tags=["Authentication"])
app.include_router(tracks.router, tags=["Tracks"])
app.include_router(reset.router, tags=["Reset"])
# Performance Test Router (NON-BASELINE)
app.include_router(performance_test.router, tags=["Performance Test"])

# Now register frontend routes for browser requests
# These will only match if the API routers didn't match (different HTTP methods or paths)
# NOTE: We don't register /health here because the API router handles it
# Frontend can use /api/health or /health/components for health data
if frontend_build.exists():
    from fastapi import Request

    @app.get("/artifacts")
    async def artifacts_list_frontend(request: Request):
        """
        Serve frontend artifacts list page
        GET /artifacts is frontend, POST /artifacts is API (handled by router above)
        """
        index_file = frontend_build / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return {"error": "Frontend not built"}


# Initialize database on startup
@app.on_event("startup")
async def startup_event():
    logger.info("Starting up FastAPI application...")

    db_type = os.environ.get("DB_TYPE", "sqlite").lower()
    if db_type == "dynamodb":
        logger.info("Using DynamoDB backend")
        from fastapi_app.db_dynamo import init_dynamodb

        init_dynamodb()
    else:
        logger.info("Using SQLite backend")
        init_db()

    logger.info("Database initialized")


if frontend_build.exists():
    static_dir = frontend_build / "static"
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
        logger.info(f"Serving static files from {static_dir}")

    logger.info(f"Frontend will be served from {frontend_build}")
    logger.info(
        "API routers registered FIRST - they take precedence over frontend routes"
    )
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
# NOTE: API routes are registered FIRST, so they take precedence
# This route only matches if no API route matched
if frontend_build.exists():

    @app.get("/{full_path:path}")
    async def serve_frontend(full_path: str, request: Request):
        """
        Catch-all route for frontend - only matches if API routes didn't match.
        This handles React Router client-side routing.
        """
        # Double-check: Don't serve frontend for known API paths
        # (This shouldn't be needed since API routes are registered first, but safety check)
        api_paths = (
            "/docs",
            "/redoc",
            "/openapi.json",
            "/reset",
            "/authenticate",
            "/tracks",
        )
        api_prefixes = (
            "/artifact/",  # All /artifact/* routes are API
            "/artifacts/",  # /artifacts/{type}/{id} is API (GET method)
            "/health/components",  # API endpoint
            "/static/",  # Static files
        )

        if full_path in api_paths or any(
            full_path.startswith(prefix) for prefix in api_prefixes
        ):
            # This shouldn't happen since API routes are registered first
            # But if it does, return 404 to let the API router handle it
            from fastapi import HTTPException

            raise HTTPException(status_code=404, detail="Not found")

        # Serve frontend for all other routes (React Router handles routing)
        # Examples: /upload, /search, /artifacts (GET - but this is handled by specific route above)
        index_file = frontend_build / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return {
            "error": "Frontend not built. Run 'npm run build' in frontend directory."
        }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
