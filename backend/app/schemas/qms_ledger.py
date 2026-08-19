from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class QmsLedgerRead(BaseModel):
    id: int
    complaint_id: int
    committed_by_user_id: int
    committed_by_name: Optional[str] = None
    ledger_reference: str
    complaint_snapshot: dict
    ai_analysis_snapshot: Optional[dict] = None
    committed_at: datetime
