from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict

from app.models.document import DocumentStatus


class DocumentRead(BaseModel):
    id: int
    complaint_id: int
    uploaded_by_user_id: int
    original_filename: str
    content_type: str
    file_size: int
    status: DocumentStatus
    extraction_error: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DocumentDetail(DocumentRead):
    extracted_text: Optional[str] = None
