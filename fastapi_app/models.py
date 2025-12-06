"""
Pydantic Models for API Request/Response Schemas
Based on OpenAPI spec components/schemas
"""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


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
    download_url: Optional[str] = Field(
        None, description="Direct download link for stored artifact bundle"
    )
    JSProgram: Optional[str] = Field(
        None, description="JavaScript program for sensitive models"
    )

    class Config:
        # Exclude None fields from response
        exclude_none = True


class ArtifactMetadata(BaseModel):
    """Metadata for an artifact"""

    name: str
    id: int
    type: ArtifactType
    version: Optional[str] = Field(
        None, exclude=True
    )  # Internal use only, never exposed in API


class Artifact(BaseModel):
    """Complete artifact with metadata and data"""

    metadata: ArtifactMetadata
    data: ArtifactData


class ArtifactQuery(BaseModel):
    """Query parameters for searching artifacts"""

    name: str = Field(..., description="Artifact name or * for all")
    types: Optional[List[ArtifactType]] = Field(
        None, description="Optional list of artifact types to filter results"
    )


class ArtifactRegEx(BaseModel):
    """Regular expression search"""

    regex: str = Field(..., description="Regular expression pattern")


class ModelRating(BaseModel):
    """Rating scores for a model - matches OpenAPI spec exactly"""

    # Metadata
    name: str = Field(...,
                      description="Human-friendly label for the evaluated model")
    category: str = Field(...,
                          description="Model category assigned during evaluation")

    # Net Score
    net_score: float = Field(...,
                             description="Overall score synthesizing all metrics")
    net_score_latency: float = Field(
        ..., description="Time (seconds) required to compute net_score"
    )

    # Ramp Up Time
    ramp_up_time: float = Field(
        ..., description="Ease-of-adoption rating for the model"
    )
    ramp_up_time_latency: float = Field(
        ..., description="Time (seconds) required to compute ramp_up_time"
    )

    # Bus Factor
    bus_factor: float = Field(
        ..., description="Team redundancy score for the upstream project"
    )
    bus_factor_latency: float = Field(
        ..., description="Time (seconds) required to compute bus_factor"
    )

    # Performance Claims
    performance_claims: float = Field(
        ..., description="Alignment between stated and observed performance"
    )
    performance_claims_latency: float = Field(
        ..., description="Time (seconds) required to compute performance_claims"
    )

    # License
    license: float = Field(..., description="Licensing suitability score")
    license_latency: float = Field(
        ..., description="Time (seconds) required to compute license"
    )

    # Dataset and Code Score
    dataset_and_code_score: float = Field(
        ..., description="Availability and quality of accompanying datasets and code"
    )
    dataset_and_code_score_latency: float = Field(
        ..., description="Time (seconds) required to compute dataset_and_code_score"
    )

    # Dataset Quality
    dataset_quality: float = Field(
        ..., description="Quality rating for associated datasets"
    )
    dataset_quality_latency: float = Field(
        ..., description="Time (seconds) required to compute dataset_quality"
    )

    # Code Quality
    code_quality: float = Field(
        ..., description="Quality rating for provided code artifacts"
    )
    code_quality_latency: float = Field(
        ..., description="Time (seconds) required to compute code_quality"
    )

    # Reproducibility
    reproducibility: float = Field(
        ..., description="Likelihood that reported results can be reproduced"
    )
    reproducibility_latency: float = Field(
        ..., description="Time (seconds) required to compute reproducibility"
    )

    # Reviewedness
    reviewedness: float = Field(
        ..., description="Measure of peer or community review coverage"
    )
    reviewedness_latency: float = Field(
        ..., description="Time (seconds) required to compute reviewedness"
    )

    # Tree Score
    tree_score: float = Field(
        ..., description="Supply-chain health score for model dependencies"
    )
    tree_score_latency: float = Field(
        ..., description="Time (seconds) required to compute tree_score"
    )

    # Size Score (nested object)
    size_score: Dict[str, float] = Field(
        ..., description="Size suitability scores for common deployment targets"
    )
    size_score_latency: float = Field(
        ..., description="Time (seconds) required to compute size_score"
    )


class ArtifactCost(BaseModel):
    """Cost information for an artifact"""

    standalone_cost: Optional[float] = Field(None, description="Cost in MB")
    total_cost: float = Field(
        ..., description="Total cost including dependencies in MB"
    )


class ArtifactLineageNode(BaseModel):
    """Node in lineage graph"""

    artifact_id: int
    name: str
    source: str = Field(...,
                        description="Source of lineage info (e.g., config_json)")


class ArtifactLineageEdge(BaseModel):
    """Edge in lineage graph"""

    from_node_artifact_id: int
    to_node_artifact_id: int
    relationship: str = Field(
        ..., description="Type of relationship (e.g., fine_tuning_dataset)"
    )


class ArtifactLineageGraph(BaseModel):
    """Complete lineage graph"""

    nodes: List[ArtifactLineageNode]
    edges: List[ArtifactLineageEdge]
    treescore: Optional[float] = Field(
        None,
        description="Treescore: average NetScore of all parent models. "
        "0.7 for base models with no parents."
    )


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


from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

# Health component models matching OpenAPI spec

class HealthIssue(BaseModel):
    """Health issue details"""
    code: str
    severity: Literal["info", "warning", "error"]
    summary: str
    details: Optional[str] = None


class HealthLogReference(BaseModel):
    """Log reference"""
    label: str
    url: str
    tail_available: Optional[bool] = None
    last_updated_at: Optional[str] = None


class HealthTimelineEntry(BaseModel):
    """Timeline entry for metrics"""
    bucket: str
    value: float
    unit: Optional[str] = None


class HealthComponentDetail(BaseModel):
    """Detailed health status for a component (matches OpenAPI spec)"""
    id: str
    status: Literal["ok", "degraded", "critical", "unknown"]
    observed_at: str
    display_name: Optional[str] = None
    description: Optional[str] = None
    metrics: Optional[Dict[str, Any]] = None
    issues: Optional[List[HealthIssue]] = None
    timeline: Optional[List[HealthTimelineEntry]] = None
    logs: Optional[List[HealthLogReference]] = None


class HealthRequestMetrics(BaseModel):
    """Request metrics from CloudWatch"""
    data: List[Dict[str, Any]]
    window_start: str
    window_end: str
    period_minutes: int


class HealthComponentCollection(BaseModel):
    """Collection of component health statuses (matches OpenAPI spec)"""
    components: List[HealthComponentDetail]
    generated_at: str
    window_minutes: Optional[int] = 60
    request_metrics: Optional[HealthRequestMetrics] = None


class TracksResponse(BaseModel):
    """Tracks that the student plans to implement"""

    plannedTracks: List[str] = Field(
        ...,
        description="List of tracks the student plans to implement",
        examples=[["Performance track"]],
    )
