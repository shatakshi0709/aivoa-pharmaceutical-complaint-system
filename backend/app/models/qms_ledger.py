from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class QmsLedgerEntry(Base):
    """Durable, immutable record of a complaint's QMS commit. Created exactly
    once per complaint (a complaint can only ever be committed once — see
    app/services/ai_service.py::commit_complaint_record), in the same
    transaction as the status flip to COMMITTED, so the two can never
    diverge. `complaint_snapshot` captures the complaint's own field values
    at commit time — which, since AI analysis never writes those fields
    directly (see AIAnalysis), is by construction the final HUMAN-REVIEWED
    state, not raw AI output."""

    __tablename__ = 'qms_ledger_entries'

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    # No ondelete cascade — same reasoning as AuditEvent: the ledger must
    # outlive a (currently nonexistent) hard delete of its complaint.
    complaint_id: Mapped[int] = mapped_column(ForeignKey('complaints.id'), nullable=False, unique=True, index=True)
    committed_by_user_id: Mapped[int] = mapped_column(ForeignKey('users.id'), nullable=False)
    ledger_reference: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    complaint_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    ai_analysis_snapshot: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    committed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    complaint: Mapped['Complaint'] = relationship(back_populates='qms_ledger_entry')
    committed_by: Mapped['User'] = relationship()
