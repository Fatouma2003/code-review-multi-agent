from enum import Enum
from pydantic import BaseModel, Field, ConfigDict


class Decision(str, Enum):
    ACCEPTABLE = "acceptable"
    CHANGES_REQUIRED = "changes_required"
    HUMAN_REVIEW_REQUIRED = "human_review_required"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class CorrelatedFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agents: list[str] = Field(default_factory=list)
    title: str
    description: str
    files: list[str] = Field(default_factory=list)
    severity: str
    status: str
    evidence: list[str] = Field(default_factory=list)
    impact: str
    recommendation: str


class AgentCoverage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent: str
    status: str
    findings_count: int = Field(ge=0)
    files_analyzed: int = Field(default=0, ge=0)
    limitations: list[str] = Field(default_factory=list)


class SynthesisReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Decision
    risk_level: RiskLevel
    executive_summary: str
    key_risks: list[str] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    correlated_findings: list[CorrelatedFinding] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    agent_coverage: list[AgentCoverage] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    total_findings: int = Field(ge=0)
    new_findings: int = Field(ge=0)
    modified_findings: int = Field(ge=0)
    existing_findings: int = Field(ge=0)
    fixed_findings: int = Field(ge=0)
