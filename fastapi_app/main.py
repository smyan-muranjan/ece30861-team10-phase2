"""
FastAPI Main Application
ECE 461 - Trustworthy Model Registry
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import os
import logging

from api import health, artifacts, authentication, tracks
from database import init_db

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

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

# Include API routers
app.include_router(health.router, tags=["Health"])
app.include_router(artifacts.router, tags=["Artifacts"])
app.include_router(authentication.router, tags=["Authentication"])
app.include_router(tracks.router, tags=["Tracks"])

# Initialize database on startup
@app.on_event("startup")
async def startup_event():
    logger.info("Starting up FastAPI application...")
    init_db()
    logger.info("Database initialized")

# Root endpoint
@app.get("/")
async def root():
    return {
        "message": "ECE 461 Trustworthy Model Registry API",
        "version": "3.4.3",
        "docs": "/docs",
        "health": "/health"
    }

# Serve React frontend (will be added later)
# frontend_build = os.path.join(os.path.dirname(__file__), "frontend", "build")
# if os.path.exists(frontend_build):
#     app.mount("/static", StaticFiles(directory=os.path.join(frontend_build, "static")), name="static")
#     
#     @app.get("/{full_path:path}")
#     async def serve_frontend(full_path: str):
#         if full_path.startswith(("artifact", "health", "reset", "authenticate", "tracks")):
#             return {"error": "Not found"}
#         return FileResponse(os.path.join(frontend_build, "index.html"))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
