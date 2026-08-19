from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class AIAnalysisCreate(BaseModel):
    complaint_id: int
    model_name: str
    provider: Optional[str] = None
    analysis_version: Optional[str] = None
    extracted_data: Optional[str] = None
    classification: Optional[str] = None
    severity: Optional[str] = None
    risk_assessment: Optional[str] = None
    risk_level: Optional[str] = None
    recommendation: Optional[str] = None
    confidence: Optional[str] = None
    evidence_summary: Optional[str] = None


class AIAnalysisRead(AIAnalysisCreate):
    id: int
    created_at: datetime

    class Config:
        from_attributes = True
