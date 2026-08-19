"""Real LangGraph workflow for complaint analysis. Nine single-responsibility
nodes; only four of them call the LLM (extraction, classification, risk,
recommendation) — severity is derived from the classification call rather
than re-querying, and the rest are deterministic aggregation/assembly steps.
Never one giant call.
"""

from functools import partial
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from app.ai.llm_provider import LLMProvider
from app.ai.nodes import (
    assess_risk,
    assess_severity,
    classify_complaint,
    compute_confidence,
    extract_fields,
    finalize_review_state,
    generate_recommendation,
    normalize_text,
    prepare_input,
)
from app.ai.state import (
    AIAnalysisResult,
    ClassificationResult,
    ExtractionResult,
    RecommendationResult,
    RiskAssessmentResult,
)


class WorkflowState(TypedDict, total=False):
    complaint_text: str
    document_text: str
    combined_text: str
    extraction: ExtractionResult
    classification: ClassificationResult
    risk: RiskAssessmentResult
    recommendation: RecommendationResult
    overall_confidence: float
    evidence_summary: str
    messages: list[str]
    errors: list[str]


def build_graph(provider: LLMProvider):
    """Wires the nine nodes into a compiled LangGraph StateGraph. The
    provider is bound via closures here rather than threaded through the
    graph's state, keeping WorkflowState pure data."""
    graph = StateGraph(WorkflowState)

    graph.add_node('prepare_input', prepare_input)
    graph.add_node('normalize_text', normalize_text)
    graph.add_node('extract_fields', partial(extract_fields, provider=provider))
    graph.add_node('classify_complaint', partial(classify_complaint, provider=provider))
    graph.add_node('assess_severity', assess_severity)
    graph.add_node('assess_risk', partial(assess_risk, provider=provider))
    graph.add_node('generate_recommendation', partial(generate_recommendation, provider=provider))
    graph.add_node('compute_confidence', compute_confidence)
    graph.add_node('finalize_review_state', finalize_review_state)

    graph.set_entry_point('prepare_input')
    graph.add_edge('prepare_input', 'normalize_text')
    graph.add_edge('normalize_text', 'extract_fields')
    graph.add_edge('extract_fields', 'classify_complaint')
    graph.add_edge('classify_complaint', 'assess_severity')
    graph.add_edge('assess_severity', 'assess_risk')
    graph.add_edge('assess_risk', 'generate_recommendation')
    graph.add_edge('generate_recommendation', 'compute_confidence')
    graph.add_edge('compute_confidence', 'finalize_review_state')
    graph.add_edge('finalize_review_state', END)

    return graph.compile()


def run_analysis_graph(provider: LLMProvider, complaint_text: str, document_text: str) -> AIAnalysisResult:
    """Runs the full graph and returns a validated AIAnalysisResult. Never
    raises for LLM-side failures — those are captured per-stage as
    validation_errors/messages inside the result (see app/ai/nodes.py)."""
    compiled = build_graph(provider)
    initial_state: WorkflowState = {'complaint_text': complaint_text, 'document_text': document_text}
    final_state: dict[str, Any] = compiled.invoke(initial_state)

    return AIAnalysisResult(
        extraction=final_state.get('extraction', ExtractionResult()),
        classification=final_state.get('classification', ClassificationResult()),
        risk=final_state.get('risk', RiskAssessmentResult()),
        recommendation=final_state.get('recommendation', RecommendationResult()),
        overall_confidence=final_state.get('overall_confidence', 0.0),
        evidence_summary=final_state.get('evidence_summary', ''),
        model_name=provider.model,
        provider=provider.name,
        messages=final_state.get('messages', []),
        validation_errors=final_state.get('errors', []),
    )
