from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class ComplaintBase(BaseModel):
    source: str = Field(..., min_length=1)
    customer_name: str = Field(..., min_length=1)
    product_type: str = Field(..., min_length=1)
    product_name: str = Field(..., min_length=1)
    product_strength_grade: str = Field(..., min_length=1)
    batch_lot_number: str = Field(..., min_length=1)
    affected_quantity: str = Field(..., min_length=1)
    manufacturing_date: Optional[str] = None
    expiry_date: Optional[str] = None
    originating_site: Optional[str] = None
    impacted_npm: Optional[str] = None
    complaint_category: Optional[str] = None
    complaint_description: Optional[str] = None
    severity: Optional[str] = None
    suggested_next_action: Optional[str] = None
    initial_risk_assessment: Optional[str] = None


class ComplaintCreate(ComplaintBase):
    pass


class ComplaintUpdate(BaseModel):
    """Note: `status` is intentionally not editable here. Status only moves
    forward through the dedicated /analyze, /commit, and DELETE endpoints,
    each of which enforces its own role check and valid transition."""

    source: Optional[str] = None
    customer_name: Optional[str] = None
    product_type: Optional[str] = None
    product_name: Optional[str] = None
    product_strength_grade: Optional[str] = None
    batch_lot_number: Optional[str] = None
    affected_quantity: Optional[str] = None
    manufacturing_date: Optional[str] = None
    expiry_date: Optional[str] = None
    originating_site: Optional[str] = None
    impacted_npm: Optional[str] = None
    complaint_category: Optional[str] = None
    complaint_description: Optional[str] = None
    severity: Optional[str] = None
    suggested_next_action: Optional[str] = None
    initial_risk_assessment: Optional[str] = None


class ComplaintRead(ComplaintBase):
    id: int
    complaint_number: str
    status: str
    created_by_user_id: Optional[int] = None
    is_deleted: bool
    deleted_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
