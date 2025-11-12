"""
Pydantic Models for API Request/Response Schemas
Based on OpenAPI spec components/schemas
"""
from pydantic import BaseModel, Field, validator
from typing import Optional, List, Dict, Any, Literal
from datetime import datetime
from enum import Enum


class ArtifactType(str, Enum):
    """Type of artifact"""
    model = "model"
    dataset = "dataset"
    code = "code"


class ArtifactID(int):
    """Unique artifact identifier"""
    pass


class ArtifactName(str):
    """Artifact name"""
    pass


class AuthenticationToken(str):
    """Bearer token for authentication"""
    pass


class EnumerateOffset(str):
    """Pagination offset token"""
    pass


# === Request/Response Models ===

class ArtifactData(BaseModel):
    """Data for creating an artifact"""
    url: str = Field(..., description="Downloadable source URL")
    download_url: Optional[str] = Field(None, description="Direct download link for stored artifact bundle")
    JSProgram: Optional[str] = Field(None, description="JavaScript program for sensitive models")
    
    class Config:
        # Exclude None fields from response
        exclude_none = True


class ArtifactMetadata(BaseModel):
    """Metadata for an artifact"""
    name: str
    id: int
    type: ArtifactType
    version: Optional[str] = None  # Internal use only, excluded from API responses


class Artifact(BaseModel):
    """Complete artifact with metadata and data"""
    metadata: ArtifactMetadata
    data: ArtifactData


class ArtifactQuery(BaseModel):
    """Query parameters for searching artifacts"""
    name: Optional[str] = Field(None, description="Artifact name or * for all")
    version: Optional[str] = Field(None, description="Version string (exact, range, tilde, carat)")


class ArtifactRegEx(BaseModel):
    """Regular expression search"""
    regex: str = Field(..., description="Regular expression pattern")


class ModelRating(BaseModel):
    """Rating scores for a model"""
    BusFactor: float = Field(..., ge=0, le=1)
    Correctness: float = Field(..., ge=0, le=1)
    RampUp: float = Field(..., ge=0, le=1)
    ResponsiveMaintainer: float = Field(..., ge=0, le=1)
    LicenseScore: float = Field(..., ge=0, le=1)
    GoodPinningPractice: float = Field(..., ge=0, le=1)
    PullRequest: float = Field(..., ge=0, le=1)
    NetScore: float = Field(..., ge=0, le=1)
    
    # Phase 2 new metrics
    Reproducibility: float = Field(..., ge=-1, le=1, description="0=no code, 0.5=runs with debugging, 1=runs perfectly")
    Reviewedness: float = Field(..., ge=-1, le=1, description="Fraction of code reviewed, -1 if no GitHub")
    TreeScore: float = Field(..., ge=0, le=1, description="Average score of parent models")


class ArtifactCost(BaseModel):
    """Cost information for an artifact"""
    standalone_cost: Optional[float] = Field(None, description="Cost in MB")
    total_cost: float = Field(..., description="Total cost including dependencies in MB")


class ArtifactLineageNode(BaseModel):
    """Node in lineage graph"""
    artifact_id: int
    name: str
    source: str = Field(..., description="Source of lineage info (e.g., config_json)")


class ArtifactLineageEdge(BaseModel):
    """Edge in lineage graph"""
    from_node_artifact_id: int
    to_node_artifact_id: int
    relationship: str = Field(..., description="Type of relationship (e.g., fine_tuning_dataset)")


class ArtifactLineageGraph(BaseModel):
    """Complete lineage graph"""
    nodes: List[ArtifactLineageNode]
    edges: List[ArtifactLineageEdge]


class SimpleLicenseCheckRequest(BaseModel):
    """Request for license compatibility check"""
    github_url: str = Field(..., description="GitHub repository URL")


class User(BaseModel):
    """User information"""
    name: str
    is_admin: bool = False


class UserSecret(BaseModel):
    """User credentials"""
    password: str


class AuthenticationRequest(BaseModel):
    """Authentication request"""
    user: User
    secret: UserSecret


class ArtifactAuditEntry(BaseModel):
    """Audit trail entry"""
    user: User
    date: datetime
    artifact: ArtifactMetadata
    action: Literal["CREATE", "UPDATE", "DOWNLOAD", "RATE", "DELETE"]


class HealthComponentStatus(BaseModel):
    """Health status for a component"""
    component: str
    status: Literal["healthy", "degraded", "unhealthy"]
    active_issues: List[str] = []
    log_references: List[str] = []


class HealthComponentCollection(BaseModel):
    """Collection of component health statuses"""
    components: List[HealthComponentStatus]
    window_minutes: int = 60
    timeline: Optional[Dict[str, Any]] = None


class TracksResponse(BaseModel):
    """Tracks that the student plans to implement"""
    plannedTracks: List[str] = Field(
        ..., 
        description="List of tracks the student plans to implement",
        example=["Performance track"]
    )
