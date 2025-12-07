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

# Register frontend routes BEFORE API router to take precedence
# This allows browser requests to get the React app instead of JSON
# Note: These routes check Accept header - if API wants JSON, we'll handle it in the route
if frontend_build.exists():
    from fastapi import Request
    
    @app.get("/health")
    async def health_frontend(request: Request):
        """Serve frontend health dashboard page - registered before API router"""
        # Default to serving frontend for all browser requests
        # Only serve API if explicitly requested via query param or auth header
        has_auth_header = request.headers.get("X-Authorization") is not None
        is_json_format = request.query_params.get("format") == "json"
        accept_header = request.headers.get("accept", "").lower()
        
        # Only treat as API if very explicit (auth header or format param)
        # Don't rely on Accept header alone since browsers vary
        if has_auth_header or is_json_format:
            try:
                from fastapi_app.api.health import health_check
                return await health_check()
            except Exception as e:
                logger.warning(f"API call failed in frontend route, serving frontend: {e}")
        
        # Default: Serve frontend (browsers, Selenium, etc.)
        index_file = frontend_build / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return {"error": "Frontend not built"}
    
    @app.get("/artifacts/{artifact_type}/{id}")
    async def artifacts_detail_frontend(artifact_type: str, id: str, request: Request):
        """Serve frontend artifact detail page - registered before API router"""
        # Check if this is an API request (very explicit indicators only)
        has_auth_header = request.headers.get("X-Authorization") is not None
        is_json_format = request.query_params.get("format") == "json"
        accept_header = request.headers.get("accept", "").lower()
        user_agent = request.headers.get("user-agent", "")
        
        logger.info(f"🔵 Frontend route matched: /artifacts/{artifact_type}/{id}")
        logger.info(f"   Accept: {accept_header[:100] if accept_header else 'None'}")
        logger.info(f"   User-Agent: {user_agent[:80] if user_agent else 'None'}")
        logger.info(f"   Has Auth: {has_auth_header}, Format param: {is_json_format}")
        
        # Check if this is an API request
        # API requests from axios/fetch send Accept: application/json
        # Browser requests send Accept: text/html or Accept: */*
        wants_json = accept_header and "application/json" in accept_header
        wants_html = accept_header and "text/html" in accept_header
        
        # Treat as API if:
        # 1. Has auth header (API clients send this)
        # 2. Has format=json param (explicit API request)
        # 3. Explicitly wants JSON and NOT HTML (axios/fetch from frontend)
        is_api_request = (
            has_auth_header or
            is_json_format or
            (wants_json and not wants_html)
        )
        
        if is_api_request:
            logger.info("   → Detected as API request, calling API handler")
            try:
                from fastapi_app.api.artifacts import get_artifact
                from fastapi_app.models import ArtifactType
                artifact_type_enum = ArtifactType(artifact_type.lower())
                auth_header = request.headers.get("X-Authorization")
                result = await get_artifact(artifact_type_enum, id, auth_header)
                logger.info("   → API handler returned successfully")
                return result
            except Exception as e:
                logger.warning(f"   → API call failed, falling back to frontend: {e}")
        
        # Default: Serve frontend for ALL browser/Selenium requests
        logger.info("   → Serving frontend React app")
        index_file = frontend_build / "index.html"
        if index_file.exists():
            logger.info(f"   → Found index.html at {index_file}")
            return FileResponse(str(index_file))
        else:
            logger.error(f"   → index.html NOT FOUND at {index_file}")
        return {"error": "Frontend not built"}
    
    @app.get("/artifacts")
    async def artifacts_list_frontend(request: Request):
        """Serve frontend artifacts list page - registered before API router"""
        # GET /artifacts is frontend, POST /artifacts is API (handled by router)
        index_file = frontend_build / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return {"error": "Frontend not built"}

# Include API routers (must be before catch-all route)
# Note: API /health endpoint is at /api/health to avoid conflict with frontend /health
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
if frontend_build.exists():
    static_dir = frontend_build / "static"
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
        logger.info(f"Serving static files from {static_dir}")

    logger.info(f"Frontend will be served from {frontend_build}")
    logger.info("Frontend /health route registered (takes precedence over API /health)")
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
        # Don't serve frontend for specific API routes
        # Note: /artifacts (GET) and /health (GET) can be frontend routes,
        # but API endpoints like /artifact/*, /health/components, etc. should be blocked
        
        # Exact API endpoints (these are handled by routers above)
        exact_api_paths = (
            "/docs",
            "/redoc",
            "/openapi.json",
            "/reset",
            "/authenticate",
            "/tracks",
        )
        if full_path in exact_api_paths:
            return {"error": "Not found"}
        
        # API path prefixes (more specific to avoid blocking frontend routes)
        # /artifact/* (singular) - API endpoints like /artifact/model/4/rate
        # /health/components - API endpoint (but /health itself is also frontend)
        # /static/* - static files
        api_prefixes = (
            "/artifact/",  # API endpoints
            "/health/components",  # API endpoint
            "/static/",  # Static files
        )
        if any(full_path.startswith(prefix) for prefix in api_prefixes):
            return {"error": "Not found"}
        
        # Special cases:
        # - /artifacts: POST is API, GET is frontend (we allow GET through)
        # - /health: GET is both API and frontend (API route matches first, but we want frontend for browser)
        #   For now, /health will return JSON from API. To get frontend, use a different path or
        #   we need to move API health to /api/health
        
        # Serve index.html for all other routes (React Router handles routing)
        # This includes: /artifacts (GET), /artifacts/model/4, /upload, /search, etc.
        # Note: /health will be served by API endpoint above, not frontend (limitation)
        index_file = frontend_build / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        return {
            "error": "Frontend not built. Run 'npm run build' in frontend directory."
        }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
