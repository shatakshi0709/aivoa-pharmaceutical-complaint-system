from sqlalchemy.orm import Session

from app.ai.graph import run_analysis_graph
from app.ai.llm_provider import LLMProvider, LLMProviderError, get_llm_provider
from app.ai.state import AIAnalysisResult
from app.models.ai_analysis import AIAnalysis
from app.models.audit_event import AuditEventType
from app.models.complaint import Complaint
from app.models.document import DocumentStatus
from app.models.qms_ledger import QmsLedgerEntry
from app.models.user import User
from app.schemas.complaint import ComplaintRead
from app.services.audit_service import log_audit_event
from app.services.complaint_service import (
    STATUS_AI_ANALYZED,
    STATUS_AI_PROCESSING,
    STATUS_COMMITTED,
    STATUS_READY_TO_COMMIT,
    InvalidTransitionError,
)

MAX_DOCUMENT_TEXT_CHARS = 6_000


class AIServiceUnavailableError(Exception):
    """Raised when the AI provider itself cannot be reached/used at all
    (missing/invalid config, timeout, rate limit, provider outage). Distinct
    from a single stage falling back inside the graph — this means the
    whole analysis could not run."""


def _build_complaint_text(complaint: Complaint) -> str:
    return complaint.complaint_description or ' '.join(
        filter(
            None,
            [
                complaint.customer_name,
                complaint.product_name,
                complaint.batch_lot_number,
                complaint.affected_quantity,
                complaint.complaint_category,
                complaint.severity,
            ],
        )
    )


def _gather_document_text(complaint: Complaint) -> str:
    """Only successfully-extracted document text is ever sent to the LLM —
    no filesystem paths, no metadata beyond a human-readable label."""
    chunks: list[str] = []
    for document in complaint.documents:
        if document.status == DocumentStatus.TEXT_EXTRACTED and document.extracted_text:
            chunks.append(f'[Document: {document.original_filename}]\n{document.extracted_text}')
    combined = '\n\n'.join(chunks)
    return combined[:MAX_DOCUMENT_TEXT_CHARS]


def analyze_complaint_record(
    db: Session, complaint: Complaint, current_user: User, provider: LLMProvider | None = None
) -> tuple[AIAnalysis, AIAnalysisResult]:
    """Runs the AI analysis graph and persists the result. Deliberately does
    NOT write any AI-suggested value onto the Complaint row — those stay
    inside the AIAnalysis record as suggestions for a human QA reviewer to
    accept/modify/reject via the normal PATCH endpoint.

    Status moves PENDING_TRIAGE|AI_ANALYZED|READY_TO_COMMIT -> AI_PROCESSING
    *before* the (potentially slow) graph runs, committed immediately so the
    status genuinely reflects work in progress rather than being set
    retroactively. On success it moves to AI_ANALYZED. On any failure it
    reverts to whatever status it had before this call, so a failed run can
    never be mistaken for a successful one and never leaves the complaint
    stuck in AI_PROCESSING."""
    if complaint.is_deleted:
        raise InvalidTransitionError('Cannot analyze a deleted complaint')
    if complaint.status == STATUS_COMMITTED:
        raise InvalidTransitionError('Cannot analyze a complaint that has already been committed')

    previous_status = complaint.status
    complaint.status = STATUS_AI_PROCESSING
    log_audit_event(
        db,
        complaint_id=complaint.id,
        actor_user_id=current_user.id,
        event_type=AuditEventType.AI_PROCESSING_STARTED,
        details={'previous_status': previous_status},
    )
    db.commit()
    db.refresh(complaint)

    if provider is None:
        try:
            provider = get_llm_provider()
        except LLMProviderError as exc:
            complaint.status = previous_status
            db.commit()
            raise AIServiceUnavailableError(str(exc)) from exc

    complaint_text = _build_complaint_text(complaint)
    document_text = _gather_document_text(complaint)

    try:
        result: AIAnalysisResult = run_analysis_graph(provider, complaint_text, document_text)
    except LLMProviderError as exc:
        # The graph/nodes already catch per-stage provider errors; this only
        # triggers for a failure outside any stage (defensive, shouldn't
        # normally happen given the nodes' own try/except).
        complaint.status = previous_status
        db.commit()
        raise AIServiceUnavailableError(str(exc)) from exc

    analysis = AIAnalysis(
        complaint_id=complaint.id,
        model_name=result.model_name,
        provider=result.provider,
        analysis_version=result.analysis_version,
        extracted_data=result.model_dump_json(),
        classification=result.classification.category.value,
        severity=result.classification.severity.value,
        risk_assessment=result.risk.rationale,
        risk_level=result.risk.risk_level.value,
        recommendation=result.recommendation.recommendation.value,
        confidence=str(result.overall_confidence),
        evidence_summary=result.evidence_summary,
    )
    db.add(analysis)
    complaint.status = STATUS_AI_ANALYZED
    log_audit_event(
        db,
        complaint_id=complaint.id,
        actor_user_id=current_user.id,
        event_type=AuditEventType.AI_ANALYSIS_COMPLETED,
        # Only the AI's own conclusions — no raw complaint/document text —
        # is worth recording here; keeps the audit row small and free of
        # anything resembling a second copy of sensitive input data.
        details={
            'classification': analysis.classification,
            'severity': analysis.severity,
            'risk_level': analysis.risk_level,
            'confidence': analysis.confidence,
        },
    )
    db.commit()
    db.refresh(complaint)
    db.refresh(analysis)
    return analysis, result


def _latest_analysis(complaint: Complaint) -> AIAnalysis | None:
    if not complaint.ai_analyses:
        return None
    return max(complaint.ai_analyses, key=lambda analysis: analysis.created_at)


def _next_ledger_reference(ledger_id: int) -> str:
    return f'QMS-{ledger_id:06d}'


def commit_complaint_record(db: Session, complaint: Complaint, current_user: User) -> tuple[Complaint, QmsLedgerEntry]:
    """The QMS commit. Atomic: verifies authorization/state, captures the
    final (human-reviewed) complaint snapshot, creates the durable ledger
    entry, flips status to COMMITTED, and logs the QMS_COMMITTED audit event
    — all as one transaction (a single db.commit() at the end). If anything
    raises before that commit, nothing here is persisted: no ledger row
    without a COMMITTED complaint, and no COMMITTED complaint without a
    ledger row.

    Commit is a purely human-triggered action (the route requires
    QA_REVIEWER/ADMIN auth) — the AI never calls this itself, and never
    triggers analysis on the caller's behalf. A complaint can only be
    committed once it has been explicitly marked READY_TO_COMMIT via the
    human-review gate (mark_ready_to_commit), which itself can only be
    reached from AI_ANALYZED — so a commit is structurally guaranteed to
    always have at least one AIAnalysis row behind it. The commit itself
    only ever changes `status`, never any AI-suggested field — the snapshot
    below is exactly what's already on the complaint row, which by
    construction is the human-reviewed state (AI analysis never writes
    complaint fields directly)."""
    if complaint.is_deleted:
        raise InvalidTransitionError('Cannot commit a deleted complaint')
    if complaint.status == STATUS_COMMITTED:
        raise InvalidTransitionError('Complaint has already been committed')
    if complaint.status != STATUS_READY_TO_COMMIT:
        raise InvalidTransitionError(
            f'Complaint must be READY_TO_COMMIT before it can be committed (current status: {complaint.status})'
        )

    latest_analysis = _latest_analysis(complaint)
    ai_analysis_snapshot = None
    if latest_analysis is not None:
        ai_analysis_snapshot = {
            'analysis_id': latest_analysis.id,
            'model_name': latest_analysis.model_name,
            'provider': latest_analysis.provider,
            'analysis_version': latest_analysis.analysis_version,
            'classification': latest_analysis.classification,
            'severity': latest_analysis.severity,
            'risk_level': latest_analysis.risk_level,
            'risk_assessment': latest_analysis.risk_assessment,
            'recommendation': latest_analysis.recommendation,
            'confidence': latest_analysis.confidence,
            'evidence_summary': latest_analysis.evidence_summary,
        }

    complaint.status = STATUS_COMMITTED

    ledger_entry = QmsLedgerEntry(
        complaint_id=complaint.id,
        committed_by_user_id=current_user.id,
        ledger_reference='',  # placeholder, filled in below once the row has an id
        complaint_snapshot=ComplaintRead.model_validate(complaint).model_dump(mode='json'),
        ai_analysis_snapshot=ai_analysis_snapshot,
    )
    db.add(ledger_entry)
    db.flush()  # assigns ledger_entry.id without ending the transaction
    ledger_entry.ledger_reference = _next_ledger_reference(ledger_entry.id)

    log_audit_event(
        db,
        complaint_id=complaint.id,
        actor_user_id=current_user.id,
        event_type=AuditEventType.QMS_COMMITTED,
        details={'ledger_reference': ledger_entry.ledger_reference},
    )

    db.commit()
    db.refresh(complaint)
    db.refresh(ledger_entry)
    return complaint, ledger_entry
