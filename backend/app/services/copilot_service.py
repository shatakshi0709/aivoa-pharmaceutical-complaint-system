from sqlalchemy.orm import Session

from app.ai.llm_provider import LLMProvider, LLMProviderError, get_llm_provider
from app.ai.state import CopilotIntent, CopilotIntentResult
from app.ai.tools import allowed_copilot_updates, parse_copilot_message
from app.models.ai_analysis import AIAnalysis
from app.models.audit_event import AuditEventType
from app.models.complaint import Complaint
from app.models.copilot_message import CopilotMessage
from app.models.user import User
from app.schemas.complaint import ComplaintRead, ComplaintUpdate
from app.services.complaint_service import ensure_can_edit_complaint, update_complaint_record

# Fields required to create a complaint (mirrors ComplaintBase's required
# fields) — used only for the "what's missing" answer, not for validation.
REQUIRED_FIELDS = [
    'source',
    'customer_name',
    'product_type',
    'product_name',
    'product_strength_grade',
    'batch_lot_number',
    'affected_quantity',
]
OPTIONAL_FIELDS_OF_INTEREST = [
    'manufacturing_date',
    'expiry_date',
    'originating_site',
    'impacted_npm',
    'complaint_description',
]


def _latest_analysis(complaint: Complaint) -> AIAnalysis | None:
    if not complaint.ai_analyses:
        return None
    return max(complaint.ai_analyses, key=lambda analysis: analysis.created_at)


def _build_complaint_context(complaint: Complaint) -> str:
    """Only the complaint's own current data (and its own latest AI
    analysis, if any) — never other complaints, never filesystem/document
    paths — so explanation answers are always grounded in real, current
    data rather than invented."""
    fields = {
        'complaint_number': complaint.complaint_number,
        'status': complaint.status,
        'source': complaint.source,
        'customer_name': complaint.customer_name,
        'product_type': complaint.product_type,
        'product_name': complaint.product_name,
        'product_strength_grade': complaint.product_strength_grade,
        'batch_lot_number': complaint.batch_lot_number,
        'affected_quantity': complaint.affected_quantity,
        'manufacturing_date': complaint.manufacturing_date,
        'expiry_date': complaint.expiry_date,
        'originating_site': complaint.originating_site,
        'impacted_npm': complaint.impacted_npm,
        'complaint_category': complaint.complaint_category,
        'complaint_description': complaint.complaint_description,
        'severity': complaint.severity,
        'suggested_next_action': complaint.suggested_next_action,
        'initial_risk_assessment': complaint.initial_risk_assessment,
    }
    latest = _latest_analysis(complaint)
    if latest:
        fields['ai_classification'] = latest.classification
        fields['ai_severity'] = latest.severity
        fields['ai_risk_level'] = latest.risk_level
        fields['ai_risk_rationale'] = latest.risk_assessment
        fields['ai_evidence_summary'] = latest.evidence_summary
    return '\n'.join(f'{key}: {value}' for key, value in fields.items() if value)


def _missing_fields_message(complaint: Complaint) -> str:
    missing_required = [f for f in REQUIRED_FIELDS if not getattr(complaint, f)]
    missing_optional = [f for f in OPTIONAL_FIELDS_OF_INTEREST if not getattr(complaint, f)]

    if not missing_required and not missing_optional:
        return 'All complaint fields are filled in — nothing appears to be missing.'

    parts = []
    if missing_required:
        parts.append('Still missing (required): ' + ', '.join(missing_required) + '.')
    if missing_optional:
        parts.append('Not yet provided (optional): ' + ', '.join(missing_optional) + '.')
    return ' '.join(parts)


def _classification_explanation(complaint: Complaint) -> str:
    latest = _latest_analysis(complaint)
    if not latest or not latest.classification:
        return 'No AI analysis has been run on this complaint yet, so there\'s no classification to explain. Run "Analyze with AI" first.'

    explanation = f'This complaint was classified as "{latest.classification}"'
    if latest.severity:
        explanation += f' with severity "{latest.severity}"'
    explanation += '.'
    if latest.evidence_summary:
        explanation += f' Evidence: {latest.evidence_summary}'
    return explanation


def _risk_explanation(complaint: Complaint) -> str:
    latest = _latest_analysis(complaint)
    if not latest or not latest.risk_level:
        return 'No AI analysis has been run on this complaint yet, so there\'s no risk assessment to explain. Run "Analyze with AI" first.'

    explanation = f'The risk level was assessed as "{latest.risk_level}"'
    if latest.risk_assessment:
        explanation += f': {latest.risk_assessment}'
    else:
        explanation += '.'
    return explanation


def handle_copilot_message(
    db: Session,
    complaint: Complaint,
    current_user: User,
    message_text: str,
    provider: LLMProvider | None = None,
) -> dict:
    """Parses the message into a structured intent and, for update intents,
    applies it through the exact same validated update path as a manual
    PATCH — the Copilot has no other way to touch the database. Read-only
    intents never require edit permission, only view access (already
    enforced by the caller resolving `complaint` via get_visible_complaint_or_404)."""
    messages: list[str] = []
    errors: list[str] = []

    if provider is None:
        try:
            provider = get_llm_provider()
        except LLMProviderError:
            provider = None

    if provider is None:
        intent_result = CopilotIntentResult(
            intent=CopilotIntent.CLARIFICATION_NEEDED,
            reasoning='The AI Copilot is temporarily unavailable right now (no AI provider configured).',
        )
    else:
        context = _build_complaint_context(complaint)
        intent_result = parse_copilot_message(provider, message_text, context, messages, errors)

    updates_applied: dict[str, str] = {}

    if intent_result.intent in (CopilotIntent.UPDATE_FIELD, CopilotIntent.UPDATE_MULTIPLE_FIELDS):
        # Hard whitelist enforced here regardless of what the model proposed
        # — this, not the prompt, is the actual safety boundary. Only fields
        # in allowed_copilot_updates() can ever be touched, and the value
        # still goes through ComplaintUpdate's own Pydantic validation.
        allowed = allowed_copilot_updates()
        safe_updates = {field: value for field, value in intent_result.updates.items() if field in allowed and value}

        if not safe_updates:
            reply_message = (
                "I couldn't find any supported fields to update in that request. "
                'I can update: ' + ', '.join(sorted(allowed)) + '.'
            )
        else:
            ensure_can_edit_complaint(complaint, current_user)  # raises 403 if not permitted
            update_payload = ComplaintUpdate(**safe_updates)
            complaint = update_complaint_record(
                db,
                complaint,
                update_payload,
                current_user,
                event_type=AuditEventType.COPILOT_UPDATE,
                extra_details={'intent': intent_result.intent.value},
            )
            updates_applied = safe_updates
            changed = '; '.join(f'{field.replace("_", " ")} → "{value}"' for field, value in safe_updates.items())
            reply_message = f'Updated {changed}.'
    elif intent_result.intent == CopilotIntent.ASK_MISSING_INFORMATION:
        reply_message = _missing_fields_message(complaint)
    elif intent_result.intent == CopilotIntent.EXPLAIN_CLASSIFICATION:
        reply_message = _classification_explanation(complaint)
    elif intent_result.intent == CopilotIntent.EXPLAIN_RISK:
        reply_message = _risk_explanation(complaint)
    elif intent_result.intent == CopilotIntent.CLARIFICATION_NEEDED:
        reply_message = intent_result.reasoning or "Could you clarify what you'd like me to do?"
    else:
        reply_message = (
            'I can help update complaint fields, explain the AI classification or risk assessment, '
            'or tell you what information is still missing.'
        )

    db.add(CopilotMessage(complaint_id=complaint.id, role='user', message=message_text))
    db.add(
        CopilotMessage(
            complaint_id=complaint.id,
            role='assistant',
            message=reply_message,
            intent=intent_result.intent.value,
        )
    )
    db.commit()
    db.refresh(complaint)

    return {
        'intent': intent_result.intent.value,
        'message': reply_message,
        'updates_applied': updates_applied,
        'complaint': ComplaintRead.model_validate(complaint),
    }
