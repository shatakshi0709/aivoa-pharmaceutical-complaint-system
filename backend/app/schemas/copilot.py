from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from app.schemas.complaint import ComplaintRead


class CopilotMessageCreate(BaseModel):
    complaint_id: int
    role: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1)
    intent: Optional[str] = None
    tool_called: Optional[str] = None


class CopilotMessageRead(CopilotMessageCreate):
    id: int
    created_at: datetime

    class Config:
        from_attributes = True


class CopilotMessageIn(BaseModel):
    complaint_id: int
    message: str = Field(..., min_length=1, max_length=2000)


class CopilotResponse(BaseModel):
    intent: str
    message: str
    updates_applied: dict[str, str] = Field(default_factory=dict)
    complaint: ComplaintRead
