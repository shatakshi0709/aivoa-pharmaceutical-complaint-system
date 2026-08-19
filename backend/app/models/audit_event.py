import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class AuditEventType(str, enum.Enum):
    COMPLAINT_CREATED = 'COMPLAINT_CREATED'
    DOCUMENT_UPLOADED = 'DOCUMENT_UPLOADED'
    DOCUMENT_EXTRACTION_COMPLETED = 'DOCUMENT_EXTRACTION_COMPLETED'
    AI_PROCESSING_STARTED = 'AI_PROCESSING_STARTED'
    AI_ANALYSIS_COMPLETED = 'AI_ANALYSIS_COMPLETED'
    FIELD_UPDATED = 'FIELD_UPDATED'
    COPILOT_UPDATE = 'COPILOT_UPDATE'
    HUMAN_REVIEW = 'HUMAN_REVIEW'
    READY_FOR_COMMIT = 'READY_FOR_COMMIT'
    QMS_COMMITTED = 'QMS_COMMITTED'


class AuditEvent(Base):
    __tablename__ = 'audit_events'

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    # No ondelete cascade, deliberately: a complaint is only ever soft-deleted
    # (is_deleted flag) in this app, never hard-deleted, so this never fires
    # in practice — but if a hard delete were ever added, the audit trail
    # must not silently vanish with it. Default FK behavior (RESTRICT) forces
    # that to be an explicit decision instead.
    complaint_id: Mapped[int] = mapped_column(ForeignKey('complaints.id'), nullable=False, index=True)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey('users.id'), nullable=True)
    event_type: Mapped[AuditEventType] = mapped_column(Enum(AuditEventType, name='audit_event_type'), nullable=False)
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    complaint: Mapped['Complaint'] = relationship(back_populates='audit_events')
    actor: Mapped['User | None'] = relationship()
