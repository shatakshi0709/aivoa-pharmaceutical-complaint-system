from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class AuditEventRead(BaseModel):
    id: int
    complaint_id: int
    actor_user_id: Optional[int] = None
    actor_name: Optional[str] = None
    event_type: str
    details: dict
    created_at: datetime
