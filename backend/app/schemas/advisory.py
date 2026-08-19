"""Response shapes for the Root Cause Recommendation and Complaint Summary
bonus features. Both are advisory-only and computed on demand — neither is
persisted, so there is no corresponding SQLAlchemy model."""

from pydantic import BaseModel, ConfigDict


class RootCauseRecommendationRead(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    complaint_id: int
    label: str = 'AI SUGGESTED — Not a final decision'
    root_cause: str
    sufficient_evidence: bool
    rationale: str
    confidence: float
    model_name: str
    provider: str


class ComplaintSummaryRead(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    complaint_id: int
    label: str = 'AI-generated — advisory only'
    summary: str
    sufficient_evidence: bool
    model_name: str
    provider: str
