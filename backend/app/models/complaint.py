from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.models.ai_analysis import AIAnalysis
from app.models.audit_event import AuditEvent
from app.models.copilot_message import CopilotMessage
from app.models.document import Document
from app.models.qms_ledger import QmsLedgerEntry


class Complaint(Base):
    __tablename__ = 'complaints'

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    complaint_number: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(50), nullable=False)
    customer_name: Mapped[str] = mapped_column(String(255), nullable=False)
    product_type: Mapped[str] = mapped_column(String(50), nullable=False)
    product_name: Mapped[str] = mapped_column(String(255), nullable=False)
    product_strength_grade: Mapped[str] = mapped_column(String(255), nullable=False)
    batch_lot_number: Mapped[str] = mapped_column(String(200), nullable=False)
    affected_quantity: Mapped[str] = mapped_column(String(200), nullable=False)
    manufacturing_date: Mapped[str | None] = mapped_column(String(100), nullable=True)
    expiry_date: Mapped[str | None] = mapped_column(String(100), nullable=True)
    originating_site: Mapped[str | None] = mapped_column(String(200), nullable=True)
    impacted_npm: Mapped[str | None] = mapped_column(String(255), nullable=True)
    complaint_category: Mapped[str | None] = mapped_column(String(200), nullable=True)
    complaint_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    severity: Mapped[str | None] = mapped_column(String(50), nullable=True)
    suggested_next_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    initial_risk_assessment: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), default='PENDING_TRIAGE', nullable=False)
    created_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey('users.id', ondelete='SET NULL'), nullable=True
    )
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    ai_analyses: Mapped[list['AIAnalysis']] = relationship(back_populates='complaint', cascade='all, delete-orphan')
    copilot_messages: Mapped[list['CopilotMessage']] = relationship(back_populates='complaint', cascade='all, delete-orphan')
    documents: Mapped[list['Document']] = relationship(back_populates='complaint', cascade='all, delete-orphan')
    # Deliberately no delete-orphan cascade here: audit/ledger records are the
    # durable trail and must not disappear via ORM cascade even if a complaint
    # row were ever deleted (today it's always soft-deleted, never removed).
    audit_events: Mapped[list['AuditEvent']] = relationship(back_populates='complaint', order_by='AuditEvent.created_at')
    qms_ledger_entry: Mapped['QmsLedgerEntry | None'] = relationship(back_populates='complaint', uselist=False)
