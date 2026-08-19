from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_roles
from app.database.session import get_db
from app.models.audit_event import AuditEvent, AuditEventType
from app.models.complaint import Complaint
from app.models.qms_ledger import QmsLedgerEntry
from app.models.user import User, UserRole
from app.schemas.advisory import ComplaintSummaryRead, RootCauseRecommendationRead
from app.schemas.audit import AuditEventRead
from app.schemas.complaint import ComplaintCreate, ComplaintRead, ComplaintUpdate
from app.schemas.qms_ledger import QmsLedgerRead
from app.services.advisory_service import generate_complaint_summary, generate_root_cause_recommendation
from app.services.ai_service import AIServiceUnavailableError, analyze_complaint_record, commit_complaint_record
from app.services.audit_service import log_audit_event
from app.services.complaint_service import (
    InvalidTransitionError,
    create_complaint_record,
    ensure_can_edit_complaint,
    get_visible_complaint_or_404,
    mark_ready_to_commit,
    soft_delete_complaint,
    update_complaint_record,
)

router = APIRouter(prefix='/complaints', tags=['Complaints'])

_REVIEWER_ROLES = (UserRole.QA_REVIEWER, UserRole.ADMIN)
_get_visible_complaint = get_visible_complaint_or_404


@router.get('', response_model=dict)
def list_complaints(
    include_deleted: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(Complaint)
    if current_user.role == UserRole.SUBMITTER:
        query = query.filter(Complaint.created_by_user_id == current_user.id, Complaint.is_deleted.is_(False))
    elif not (include_deleted and current_user.role == UserRole.ADMIN):
        query = query.filter(Complaint.is_deleted.is_(False))

    complaints = query.order_by(Complaint.created_at.desc()).all()
    return {'items': [ComplaintRead.model_validate(item).model_dump(mode='json') for item in complaints]}


@router.post('', status_code=status.HTTP_201_CREATED, response_model=ComplaintRead)
def create_complaint(
    payload: ComplaintCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    complaint = create_complaint_record(db, payload, current_user)
    return ComplaintRead.model_validate(complaint)


@router.get('/{complaint_id}', response_model=ComplaintRead)
def get_complaint(
    complaint_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    complaint = _get_visible_complaint(db, complaint_id, current_user)
    return ComplaintRead.model_validate(complaint)


@router.patch('/{complaint_id}', response_model=ComplaintRead)
def update_complaint(
    complaint_id: int,
    payload: ComplaintUpdate,
    review_action: str | None = Query(None, pattern='^(accept|modify|reject)$'),
    rejected_field: str | None = Query(None, max_length=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """`review_action` is an optional signal (not part of the body schema)
    sent only by the AIReviewPanel when acting on an AI suggestion — used
    purely for accurate audit logging (HUMAN_REVIEW vs a generic
    FIELD_UPDATED); it never changes what fields are actually allowed to be
    updated.

    'reject' is a dead end handled entirely here: it records that the
    reviewer declined a suggestion, and deliberately does nothing else — no
    field on `payload` is ever applied and no status transition occurs, so
    a rejection can never be mistaken for a field change in the audit trail."""
    complaint = _get_visible_complaint(db, complaint_id, current_user)
    ensure_can_edit_complaint(complaint, current_user)

    if review_action == 'reject':
        details = {'review_action': 'reject'}
        if rejected_field:
            details['field'] = rejected_field
        log_audit_event(
            db,
            complaint_id=complaint.id,
            actor_user_id=current_user.id,
            event_type=AuditEventType.HUMAN_REVIEW,
            details=details,
        )
        db.commit()
        db.refresh(complaint)
        return ComplaintRead.model_validate(complaint)

    if review_action:
        updated = update_complaint_record(
            db,
            complaint,
            payload,
            current_user,
            event_type=AuditEventType.HUMAN_REVIEW,
            extra_details={'review_action': review_action},
        )
    else:
        updated = update_complaint_record(db, complaint, payload, current_user)
    return ComplaintRead.model_validate(updated)


@router.post('/{complaint_id}/analyze', dependencies=[Depends(require_roles(*_REVIEWER_ROLES))])
def analyze_complaint(
    complaint_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    complaint = _get_visible_complaint(db, complaint_id, current_user)

    try:
        analysis, result = analyze_complaint_record(db, complaint, current_user)
    except InvalidTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except AIServiceUnavailableError as exc:
        # Never leak provider internals (auth headers, stack traces) to the
        # client — just enough detail for a reviewer to know to retry later
        # or contact an admin about the AI provider configuration.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='AI analysis is temporarily unavailable. You can still review and commit this complaint manually.',
        ) from exc

    return {
        'complaint_id': complaint.id,
        'analysis_id': analysis.id,
        'label': 'AI SUGGESTION',
        'classification': analysis.classification,
        'severity': analysis.severity,
        'risk_assessment': analysis.risk_assessment,
        'risk_level': analysis.risk_level,
        'recommendation': analysis.recommendation,
        'confidence': analysis.confidence,
        'evidence_summary': analysis.evidence_summary,
        'model_name': analysis.model_name,
        'provider': analysis.provider,
        'analysis_version': analysis.analysis_version,
        'created_at': analysis.created_at,
        'extracted_fields': result.extraction.extracted.model_dump(),
        'uncertain_fields': result.extraction.uncertain_fields,
        'status': complaint.status,
        'validation_errors': result.validation_errors,
        'messages': result.messages,
    }


@router.post(
    '/{complaint_id}/root-cause-recommendation',
    response_model=RootCauseRecommendationRead,
    dependencies=[Depends(require_roles(*_REVIEWER_ROLES))],
)
def get_root_cause_recommendation(
    complaint_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Optional bonus feature: advisory-only, computed on demand from the
    existing complaint record and its latest AI analysis (if any). Never
    persisted and never applied to the complaint automatically — a human
    reviewer remains responsible for the actual root cause determination."""
    complaint = _get_visible_complaint(db, complaint_id, current_user)

    try:
        result, model_name, provider_name = generate_root_cause_recommendation(complaint)
    except AIServiceUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Root cause recommendation is temporarily unavailable. You can still review this complaint manually.',
        ) from exc

    return RootCauseRecommendationRead(
        complaint_id=complaint.id,
        root_cause=result.root_cause,
        sufficient_evidence=result.sufficient_evidence,
        rationale=result.rationale,
        confidence=result.confidence,
        model_name=model_name,
        provider=provider_name,
    )


@router.post(
    '/{complaint_id}/summary',
    response_model=ComplaintSummaryRead,
    dependencies=[Depends(require_roles(*_REVIEWER_ROLES))],
)
def get_complaint_summary(
    complaint_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Optional bonus feature: advisory-only, user-facing summary computed on
    demand from the existing complaint record and its latest AI analysis (if
    any). Never persisted and does not modify the complaint record."""
    complaint = _get_visible_complaint(db, complaint_id, current_user)

    try:
        result, model_name, provider_name = generate_complaint_summary(complaint)
    except AIServiceUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail='Complaint summary is temporarily unavailable. You can still review this complaint manually.',
        ) from exc

    return ComplaintSummaryRead(
        complaint_id=complaint.id,
        summary=result.summary,
        sufficient_evidence=result.sufficient_evidence,
        model_name=model_name,
        provider=provider_name,
    )


@router.post('/{complaint_id}/mark-ready', response_model=ComplaintRead, dependencies=[Depends(require_roles(*_REVIEWER_ROLES))])
def mark_complaint_ready(
    complaint_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Human-review gate: the reviewer explicitly confirms AI-suggestion
    review (via the existing AIReviewPanel accept/modify/reject workflow,
    which uses the PATCH endpoint above) is complete. Only reachable from
    AI_ANALYZED; required before /commit will accept the complaint."""
    complaint = _get_visible_complaint(db, complaint_id, current_user)

    try:
        ready = mark_ready_to_commit(db, complaint, current_user)
    except InvalidTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return ComplaintRead.model_validate(ready)


@router.post('/{complaint_id}/commit', dependencies=[Depends(require_roles(*_REVIEWER_ROLES))])
def commit_complaint(
    complaint_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    complaint = _get_visible_complaint(db, complaint_id, current_user)

    try:
        committed, ledger_entry = commit_complaint_record(db, complaint, current_user)
    except InvalidTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return {
        'complaint_id': committed.id,
        'status': 'committed',
        'db_status': committed.status,
        'ledger_reference': ledger_entry.ledger_reference,
        'committed_at': ledger_entry.committed_at,
    }


@router.get('/{complaint_id}/audit', response_model=dict)
def get_complaint_audit_history(
    complaint_id: int,
    order: str = Query('desc', pattern='^(asc|desc)$'),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Visibility mirrors the complaint itself: a SUBMITTER can only see the
    audit trail for their own complaints; QA_REVIEWER/ADMIN can see any."""
    _get_visible_complaint(db, complaint_id, current_user)

    query = db.query(AuditEvent).filter(AuditEvent.complaint_id == complaint_id)
    query = query.order_by(AuditEvent.created_at.desc() if order == 'desc' else AuditEvent.created_at.asc())
    events = query.all()

    items = [
        AuditEventRead(
            id=event.id,
            complaint_id=event.complaint_id,
            actor_user_id=event.actor_user_id,
            actor_name=event.actor.full_name if event.actor else None,
            event_type=event.event_type.value,
            details=event.details,
            created_at=event.created_at,
        ).model_dump(mode='json')
        for event in events
    ]
    return {'items': items}


@router.get('/{complaint_id}/ledger', response_model=QmsLedgerRead)
def get_complaint_ledger(
    complaint_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Same visibility rule as the complaint itself. 404 if the complaint
    has never been committed — there is at most one ledger entry per
    complaint, enforced by a unique DB constraint."""
    _get_visible_complaint(db, complaint_id, current_user)

    ledger_entry = db.query(QmsLedgerEntry).filter(QmsLedgerEntry.complaint_id == complaint_id).first()
    if ledger_entry is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='This complaint has not been committed yet')

    return QmsLedgerRead(
        id=ledger_entry.id,
        complaint_id=ledger_entry.complaint_id,
        committed_by_user_id=ledger_entry.committed_by_user_id,
        committed_by_name=ledger_entry.committed_by.full_name if ledger_entry.committed_by else None,
        ledger_reference=ledger_entry.ledger_reference,
        complaint_snapshot=ledger_entry.complaint_snapshot,
        ai_analysis_snapshot=ledger_entry.ai_analysis_snapshot,
        committed_at=ledger_entry.committed_at,
    )


@router.delete('/{complaint_id}', status_code=status.HTTP_204_NO_CONTENT)
def delete_complaint(
    complaint_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.ADMIN)),
):
    complaint = db.query(Complaint).filter(Complaint.id == complaint_id).first()
    if complaint is None or complaint.is_deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Complaint not found')

    soft_delete_complaint(db, complaint)
    return None
