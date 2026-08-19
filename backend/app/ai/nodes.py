from typing import Any

from app.ai.llm_provider import LLMProvider, call_llm_stage
from app.ai.prompts import (
    CLASSIFICATION_PROMPT,
    EXTRACTION_PROMPT,
    RECOMMENDATION_PROMPT,
    RISK_PROMPT,
)
from app.ai.state import (
    ClassificationResult,
    ExtractionResult,
    RecommendationResult,
    RiskAssessmentResult,
)

# Safe input limits (section 13/19): keep prompts small and predictable
# regardless of how much complaint/document text is supplied.
MAX_COMPLAINT_TEXT_CHARS = 4_000
MAX_DOCUMENT_TEXT_CHARS = 6_000


def prepare_input(state: dict[str, Any]) -> dict[str, Any]:
    """Node 1: gather complaint text and document text into the working
    state. No filesystem paths or metadata beyond what's already public
    (original filename) ever enters here — callers pass plain text."""
    complaint_text = (state.get('complaint_text') or '').strip()
    document_text = (state.get('document_text') or '').strip()
    errors: list[str] = []
    if not complaint_text and not document_text:
        errors.append('No complaint or document text was supplied for analysis.')
    return {'complaint_text': complaint_text, 'document_text': document_text, 'errors': errors, 'messages': []}


def normalize_text(state: dict[str, Any]) -> dict[str, Any]:
    """Node 2: whitespace-normalize and truncate each text source
    independently so one oversized source can't crowd out the other."""

    def _normalize(text: str, max_chars: int) -> str:
        collapsed = ' '.join(text.split())
        return collapsed[:max_chars]

    complaint_text = _normalize(state.get('complaint_text', ''), MAX_COMPLAINT_TEXT_CHARS)
    document_text = _normalize(state.get('document_text', ''), MAX_DOCUMENT_TEXT_CHARS)
    combined = '\n\n'.join(part for part in [complaint_text, document_text] if part)
    return {'complaint_text': complaint_text, 'document_text': document_text, 'combined_text': combined}


def extract_fields(state: dict[str, Any], provider: LLMProvider) -> dict[str, Any]:
    """Node 3: structured field extraction from the normalized text."""
    messages = list(state.get('messages', []))
    errors = list(state.get('errors', []))
    combined_text = state.get('combined_text', '')

    if not combined_text:
        errors.append('Extraction skipped: no usable text after normalization.')
        return {'extraction': ExtractionResult(), 'messages': messages, 'errors': errors}

    user_prompt = f'Complaint and document text:\n"""\n{combined_text}\n"""'
    result = call_llm_stage(
        provider,
        stage='extraction',
        system_prompt=EXTRACTION_PROMPT,
        user_prompt=user_prompt,
        result_model=ExtractionResult,
        fallback=ExtractionResult(),
        messages=messages,
        errors=errors,
    )
    return {'extraction': result, 'messages': messages, 'errors': errors}


def classify_complaint(state: dict[str, Any], provider: LLMProvider) -> dict[str, Any]:
    """Node 4: category + severity classification, informed by the raw text
    and (if extraction succeeded) the structured fields."""
    messages = list(state.get('messages', []))
    errors = list(state.get('errors', []))
    combined_text = state.get('combined_text', '')
    extraction: ExtractionResult = state.get('extraction', ExtractionResult())

    if not combined_text:
        errors.append('Classification skipped: no usable text after normalization.')
        return {'classification': ClassificationResult(), 'messages': messages, 'errors': errors}

    user_prompt = (
        f'Complaint and document text:\n"""\n{combined_text}\n"""\n\n'
        f'Already-extracted fields (may be incomplete): {extraction.extracted.model_dump_json()}'
    )
    result = call_llm_stage(
        provider,
        stage='classification',
        system_prompt=CLASSIFICATION_PROMPT,
        user_prompt=user_prompt,
        result_model=ClassificationResult,
        fallback=ClassificationResult(),
        messages=messages,
        errors=errors,
    )
    return {'classification': result, 'messages': messages, 'errors': errors}


def assess_severity(state: dict[str, Any]) -> dict[str, Any]:
    """Node 5: severity is produced alongside classification in one LLM call
    (they're the same judgment call for the model) — this node's single
    responsibility is to surface/validate that severity as its own stage of
    the pipeline rather than issuing a second, redundant LLM call."""
    classification: ClassificationResult = state.get('classification', ClassificationResult())
    messages = list(state.get('messages', []))
    messages.append(f'Severity assessed as {classification.severity.value}.')
    return {'messages': messages}


def assess_risk(state: dict[str, Any], provider: LLMProvider) -> dict[str, Any]:
    """Node 6: risk assessment, informed by classification/severity."""
    messages = list(state.get('messages', []))
    errors = list(state.get('errors', []))
    combined_text = state.get('combined_text', '')
    classification: ClassificationResult = state.get('classification', ClassificationResult())

    if not combined_text:
        errors.append('Risk assessment skipped: no usable text after normalization.')
        return {'risk': RiskAssessmentResult(), 'messages': messages, 'errors': errors}

    user_prompt = (
        f'Complaint and document text:\n"""\n{combined_text}\n"""\n\n'
        f'Classification: {classification.category.value}, Severity: {classification.severity.value}'
    )
    result = call_llm_stage(
        provider,
        stage='risk',
        system_prompt=RISK_PROMPT,
        user_prompt=user_prompt,
        result_model=RiskAssessmentResult,
        fallback=RiskAssessmentResult(),
        messages=messages,
        errors=errors,
    )
    return {'risk': result, 'messages': messages, 'errors': errors}


def generate_recommendation(state: dict[str, Any], provider: LLMProvider) -> dict[str, Any]:
    """Node 7: suggested next action, informed by everything gathered so
    far. A suggestion only — never auto-applied to the complaint."""
    messages = list(state.get('messages', []))
    errors = list(state.get('errors', []))
    combined_text = state.get('combined_text', '')
    classification: ClassificationResult = state.get('classification', ClassificationResult())
    risk: RiskAssessmentResult = state.get('risk', RiskAssessmentResult())

    if not combined_text:
        errors.append('Recommendation skipped: no usable text after normalization.')
        return {'recommendation': RecommendationResult(), 'messages': messages, 'errors': errors}

    user_prompt = (
        f'Complaint and document text:\n"""\n{combined_text}\n"""\n\n'
        f'Classification: {classification.category.value}, Severity: {classification.severity.value}, '
        f'Risk level: {risk.risk_level.value} ({risk.rationale})'
    )
    result = call_llm_stage(
        provider,
        stage='recommendation',
        system_prompt=RECOMMENDATION_PROMPT,
        user_prompt=user_prompt,
        result_model=RecommendationResult,
        fallback=RecommendationResult(),
        messages=messages,
        errors=errors,
    )
    return {'recommendation': result, 'messages': messages, 'errors': errors}


def compute_confidence(state: dict[str, Any]) -> dict[str, Any]:
    """Node 8: deterministic aggregation of the per-stage confidences —
    no LLM call. A stage that fell back to a safe default contributes 0.0,
    so the overall score reflects how much of the pipeline actually ran."""
    extraction: ExtractionResult = state.get('extraction', ExtractionResult())
    classification: ClassificationResult = state.get('classification', ClassificationResult())
    risk: RiskAssessmentResult = state.get('risk', RiskAssessmentResult())
    recommendation: RecommendationResult = state.get('recommendation', RecommendationResult())

    scores = [extraction.confidence, classification.confidence, risk.confidence, recommendation.confidence]
    overall = round(sum(scores) / len(scores), 2) if scores else 0.0
    return {'overall_confidence': overall}


def finalize_review_state(state: dict[str, Any]) -> dict[str, Any]:
    """Node 9: assemble the final evidence summary. Structural assembly into
    AIAnalysisResult happens in graph.py (it needs provider/model metadata
    that isn't part of the working state) — this node's job is purely to
    summarize evidence, no LLM call."""
    extraction: ExtractionResult = state.get('extraction', ExtractionResult())
    classification: ClassificationResult = state.get('classification', ClassificationResult())
    risk: RiskAssessmentResult = state.get('risk', RiskAssessmentResult())
    recommendation: RecommendationResult = state.get('recommendation', RecommendationResult())

    parts = [
        extraction.evidence,
        classification.evidence,
        risk.evidence or risk.rationale,
        recommendation.rationale,
    ]
    evidence_summary = ' | '.join(p for p in parts if p)

    messages = list(state.get('messages', []))
    messages.append('Prepared complaint for human QA review. This is an AI suggestion, not a final decision.')
    return {'evidence_summary': evidence_summary, 'messages': messages}
