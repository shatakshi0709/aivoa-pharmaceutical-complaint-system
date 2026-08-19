from sqlalchemy.orm import Session

from app.models.audit_event import AuditEvent, AuditEventType


def log_audit_event(
    db: Session,
    *,
    complaint_id: int,
    actor_user_id: int | None,
    event_type: AuditEventType,
    details: dict | None = None,
) -> AuditEvent:
    """Adds an audit row to the session without committing — callers include
    this in whatever transaction they're already managing (e.g. the QMS
    commit transaction bundles the ledger insert, the status flip, and this
    event together), so an audit event is never recorded for an action that
    itself failed to persist."""
    event = AuditEvent(
        complaint_id=complaint_id,
        actor_user_id=actor_user_id,
        event_type=event_type,
        details=details or {},
    )
    db.add(event)
    return event
