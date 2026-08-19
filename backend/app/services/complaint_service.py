from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.audit_event import AuditEventType
from app.models.complaint import Complaint
from app.models.user import User, UserRole
from app.schemas.complaint import ComplaintCreate, ComplaintUpdate
from app.services.audit_service import log_audit_event

STATUS_PENDING_TRIAGE = 'PENDING_TRIAGE'
STATUS_AI_PROCESSING = 'AI_PROCESSING'
STATUS_AI_ANALYZED = 'AI_ANALYZED'
STATUS_READY_TO_COMMIT = 'READY_TO_COMMIT'
STATUS_COMMITTED = 'COMMITTED'

# Statuses from which a SUBMITTER may still edit their own complaint. Once AI
# review has started (any status past PENDING_TRIAGE), only QA_REVIEWER/ADMIN
# may edit — same rule as before, just re-anchored to the 5-state workflow.
_SUBMITTER_EDITABLE_STATUSES = (STATUS_PENDING_TRIAGE,)


class InvalidTransitionError(Exception):
    """Raised when a status transition is not allowed from the complaint's
    current state (e.g. analyzing/committing a deleted or already-committed
    complaint)."""


def generate_complaint_number(db: Session) -> str:
    # DB sequence guarantees a unique, monotonically increasing value even
    # under concurrent requests, unlike the previous `count(*) + 1` approach.
    next_value = db.execute(text("SELECT nextval('complaint_number_seq')")).scalar_one()
    return f'CMP-{next_value:04d}'


def create_complaint_record(db: Session, payload: ComplaintCreate, current_user: User) -> Complaint:
    complaint = Complaint(
        complaint_number=generate_complaint_number(db),
        source=payload.source,
        customer_name=payload.customer_name,
        product_type=payload.product_type,
        product_name=payload.product_name,
        product_strength_grade=payload.product_strength_grade,
        batch_lot_number=payload.batch_lot_number,
        affected_quantity=payload.affected_quantity,
        manufacturing_date=payload.manufacturing_date,
        expiry_date=payload.expiry_date,
        originating_site=payload.originating_site,
        impacted_npm=payload.impacted_npm,
        complaint_category=payload.complaint_category,
        complaint_description=payload.complaint_description,
        severity=payload.severity,
        suggested_next_action=payload.suggested_next_action,
        initial_risk_assessment=payload.initial_risk_assessment,
        status=STATUS_PENDING_TRIAGE,
        created_by_user_id=current_user.id,
    )
    db.add(complaint)
    db.flush()  # assigns complaint.id, needed by the audit event below
    log_audit_event(
        db,
        complaint_id=complaint.id,
        actor_user_id=current_user.id,
        event_type=AuditEventType.COMPLAINT_CREATED,
        details={'complaint_number': complaint.complaint_number, 'source': complaint.source},
    )
    db.commit()
    db.refresh(complaint)
    return complaint


def update_complaint_record(
    db: Session,
    complaint: Complaint,
    payload: ComplaintUpdate,
    current_user: User,
    event_type: AuditEventType = AuditEventType.FIELD_UPDATED,
    extra_details: dict | None = None,
) -> Complaint:
    """The single place any complaint field is ever mutated after creation —
    reused by a plain manual PATCH (FIELD_UPDATED, the default), the
    AIReviewPanel applying an AI suggestion (HUMAN_REVIEW, passed by the
    PATCH route when `review_action` is present), and the Copilot
    (COPILOT_UPDATE, passed by copilot_service.py) — one audit-logging code
    path instead of three. Only fields actually present in the request are
    logged as changed; no audit event is written if nothing actually changed."""
    updates = {field: value for field, value in payload.model_dump(exclude_unset=True).items() if value is not None}
    for field, value in updates.items():
        setattr(complaint, field, value)
    changed_fields = list(updates.keys())

    if changed_fields:
        details = {'fields_changed': changed_fields}
        if extra_details:
            details.update(extra_details)
        log_audit_event(
            db,
            complaint_id=complaint.id,
            actor_user_id=current_user.id,
            event_type=event_type,
            details=details,
        )

    db.commit()
    db.refresh(complaint)
    return complaint


def get_visible_complaint_or_404(db: Session, complaint_id: int, current_user: User) -> Complaint:
    """Shared authorization check used by both the complaints and documents
    routes: a SUBMITTER may only see their own, non-deleted complaints;
    QA_REVIEWER/ADMIN may see any non-deleted complaint."""
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if complaint is None or complaint.is_deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Complaint not found')
    if current_user.role == UserRole.SUBMITTER and complaint.created_by_user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='You cannot access this complaint')
    return complaint


def ensure_can_edit_complaint(complaint: Complaint, current_user: User) -> None:
    """Shared edit-permission check used by both the PATCH endpoint and the
    Copilot field-update path: a SUBMITTER may only edit their own complaint
    while it's still PENDING_TRIAGE; QA_REVIEWER/ADMIN may edit any complaint
    at any time. Raises 403 rather than returning a bool so callers can't
    forget to check the result."""
    if current_user.role == UserRole.SUBMITTER and complaint.status not in _SUBMITTER_EDITABLE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail='Complaint can no longer be edited once review has started',
        )


def mark_ready_to_commit(db: Session, complaint: Complaint, current_user: User) -> Complaint:
    """Human-review gate: a QA_REVIEWER/ADMIN explicitly confirms that AI
    suggestion review (accept/modify/reject via the existing PATCH-backed
    AIReviewPanel workflow) is complete and the complaint is ready for the
    final commit step. Only reachable from AI_ANALYZED — that status is only
    ever set once an AIAnalysis row has been persisted, so no separate
    "has an analysis" check is needed here."""
    if complaint.is_deleted:
        raise InvalidTransitionError('Cannot mark a deleted complaint ready to commit')
    if complaint.status != STATUS_AI_ANALYZED:
        raise InvalidTransitionError(
            f'Complaint must be AI_ANALYZED before it can be marked ready to commit (current status: {complaint.status})'
        )
    complaint.status = STATUS_READY_TO_COMMIT
    log_audit_event(
        db,
        complaint_id=complaint.id,
        actor_user_id=current_user.id,
        event_type=AuditEventType.READY_FOR_COMMIT,
        details={},
    )
    db.commit()
    db.refresh(complaint)
    return complaint


def soft_delete_complaint(db: Session, complaint: Complaint) -> Complaint:
    complaint.is_deleted = True
    complaint.deleted_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(complaint)
    return complaint
