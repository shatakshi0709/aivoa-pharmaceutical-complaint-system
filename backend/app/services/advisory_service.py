"""Root Cause Recommendation and Complaint Summary — optional, advisory-only
bonus features. Both are computed on demand and never persisted or written
back to the complaint record; a human reviewer remains responsible for any
resulting decision. Deliberately kept separate from app/services/ai_service.py
(the analysis/commit workflow) so this module can never affect the 5-state
workflow, the QMS ledger, or the audit trail."""

from app.ai.llm_provider import LLMProvider, LLMProviderError, call_llm_stage, get_llm_provider
from app.ai.prompts import COMPLAINT_SUMMARY_PROMPT, ROOT_CAUSE_PROMPT
from app.ai.state import ComplaintSummaryResult, RootCauseResult
from app.models.ai_analysis import AIAnalysis
from app.models.complaint import Complaint
from app.services.ai_service import AIServiceUnavailableError, _build_complaint_text, _latest_analysis

INSUFFICIENT_EVIDENCE_ROOT_CAUSE = (
    'There is not enough complaint evidence yet to suggest a root cause. Further investigation '
    '(e.g. batch records, additional documentation, or running AI analysis) is required.'
)
INSUFFICIENT_EVIDENCE_SUMMARY = 'There is not enough recorded complaint data yet to produce a meaningful summary.'


def _resolve_provider(provider: LLMProvider | None) -> LLMProvider:
    if provider is not None:
        return provider
    try:
        return get_llm_provider()
    except LLMProviderError as exc:
        raise AIServiceUnavailableError(str(exc)) from exc


def _build_advisory_context(complaint: Complaint, analysis: AIAnalysis | None) -> str:
    complaint_lines = [
        f'Customer/Source: {complaint.customer_name or "unknown"}',
        f'Product: {complaint.product_name or "unknown"}',
        f'Batch/Lot: {complaint.batch_lot_number or "unknown"}',
        f'Complaint/Defect description: {_build_complaint_text(complaint) or "not recorded"}',
        f'Recorded severity: {complaint.severity or "not recorded"}',
        f'Recorded initial risk assessment: {complaint.initial_risk_assessment or "not recorded"}',
    ]
    sections = ['Complaint record:', *complaint_lines]
    if analysis is not None:
        sections += [
            '',
            'Latest AI analysis:',
            f'AI classification: {analysis.classification or "n/a"}',
            f'AI severity: {analysis.severity or "n/a"}',
            f'AI risk level: {analysis.risk_level or "n/a"}',
            f'AI risk rationale: {analysis.risk_assessment or "n/a"}',
            f'AI recommendation: {analysis.recommendation or "n/a"}',
            f'AI evidence summary: {analysis.evidence_summary or "n/a"}',
        ]
    return '\n'.join(sections)


def _has_root_cause_evidence(complaint: Complaint, analysis: AIAnalysis | None) -> bool:
    # Root-causing needs actual defect substance, not just who/what/which-batch —
    # customer/product/batch identifiers alone are never enough to suggest a cause.
    return bool(complaint.complaint_description or (analysis is not None and analysis.evidence_summary))


def _has_summary_evidence(complaint: Complaint, analysis: AIAnalysis | None) -> bool:
    # A summary of "customer X reported product Y, batch Z" is genuinely meaningful even
    # without a free-text description, so fall back to the same identifiers ai_service uses.
    return bool(_build_complaint_text(complaint) or (analysis is not None and analysis.evidence_summary))


def generate_root_cause_recommendation(
    complaint: Complaint, provider: LLMProvider | None = None
) -> tuple[RootCauseResult, str, str]:
    """Returns (result, model_name, provider_name). model_name/provider_name
    are 'n/a' when the evidence gate short-circuits before any LLM call."""
    analysis = _latest_analysis(complaint)
    if not _has_root_cause_evidence(complaint, analysis):
        fallback = RootCauseResult(
            root_cause='', sufficient_evidence=False, rationale=INSUFFICIENT_EVIDENCE_ROOT_CAUSE, confidence=0.0
        )
        return fallback, 'n/a', 'n/a'

    resolved_provider = _resolve_provider(provider)
    context = _build_advisory_context(complaint, analysis)
    result = call_llm_stage(
        resolved_provider,
        stage='root_cause',
        system_prompt=ROOT_CAUSE_PROMPT,
        user_prompt=f'Complaint evidence:\n"""\n{context}\n"""',
        result_model=RootCauseResult,
        fallback=RootCauseResult(
            root_cause='', sufficient_evidence=False, rationale=INSUFFICIENT_EVIDENCE_ROOT_CAUSE, confidence=0.0
        ),
        messages=[],
        errors=[],
    )
    return result, resolved_provider.model, resolved_provider.name


def generate_complaint_summary(
    complaint: Complaint, provider: LLMProvider | None = None
) -> tuple[ComplaintSummaryResult, str, str]:
    """Returns (result, model_name, provider_name). model_name/provider_name
    are 'n/a' when the evidence gate short-circuits before any LLM call."""
    analysis = _latest_analysis(complaint)
    if not _has_summary_evidence(complaint, analysis):
        return ComplaintSummaryResult(summary=INSUFFICIENT_EVIDENCE_SUMMARY, sufficient_evidence=False), 'n/a', 'n/a'

    resolved_provider = _resolve_provider(provider)
    context = _build_advisory_context(complaint, analysis)
    result = call_llm_stage(
        resolved_provider,
        stage='complaint_summary',
        system_prompt=COMPLAINT_SUMMARY_PROMPT,
        user_prompt=f'Complaint evidence:\n"""\n{context}\n"""',
        result_model=ComplaintSummaryResult,
        fallback=ComplaintSummaryResult(summary=INSUFFICIENT_EVIDENCE_SUMMARY, sufficient_evidence=False),
        messages=[],
        errors=[],
    )
    return result, resolved_provider.model, resolved_provider.name
