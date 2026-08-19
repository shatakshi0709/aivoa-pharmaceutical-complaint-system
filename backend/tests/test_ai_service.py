import json

import pytest

from app.ai.graph import run_analysis_graph
from app.ai.llm_provider import (
    GroqProvider,
    LLMAuthError,
    LLMConfigError,
    LLMProviderError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
    get_llm_provider,
)
from app.ai.state import AIAnalysisResult, ClassificationResult, RiskLevel
from app.core.config import get_settings
from app.services import ai_service
from tests.conftest import FakeLLMProvider, auth_headers, client

VALID_PAYLOAD = {
    'source': 'Pharmacy',
    'customer_name': 'Apollo Pharmacy',
    'product_type': 'FDF',
    'product_name': 'Amoxicillin Capsules',
    'product_strength_grade': '500 mg',
    'batch_lot_number': 'AMX240602',
    'affected_quantity': '12 capsules',
    'complaint_description': 'Capsules appeared discolored upon receipt.',
    'severity': 'Major',
}


def _create_complaint(auth):
    response = client.post('/api/complaints', json=VALID_PAYLOAD, headers=auth_headers(auth))
    assert response.status_code == 201, response.text
    return response.json()


class RaisingProvider:
    name = 'raising'
    model = 'raising-model'

    def __init__(self, exc: Exception):
        self._exc = exc

    def complete_json(self, *args, **kwargs):
        raise self._exc


# --- LLM provider configuration -------------------------------------------------


def test_get_llm_provider_raises_when_api_key_missing(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, 'groq_api_key', '')
    with pytest.raises(LLMConfigError):
        get_llm_provider()


def test_get_llm_provider_builds_groq_provider_with_configured_model(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, 'groq_api_key', 'fake-key-for-construction-only')
    monkeypatch.setattr(settings, 'groq_model', 'gemma2-9b-it')
    provider = get_llm_provider()
    assert isinstance(provider, GroqProvider)
    assert provider.model == 'gemma2-9b-it'
    assert provider.name == 'groq'


# --- Graph execution / structured output validation -----------------------------


def test_graph_runs_all_stages_and_produces_valid_result():
    call_log: list[str] = []
    result = run_analysis_graph(FakeLLMProvider(call_log), VALID_PAYLOAD['complaint_description'], '')

    assert call_log == ['extraction', 'classification', 'risk', 'recommendation']
    assert isinstance(result, AIAnalysisResult)
    assert result.label == 'AI SUGGESTION'
    assert result.classification.category.value == 'Product Defect - Discoloration'
    assert result.risk.risk_level == RiskLevel.HIGH
    assert result.overall_confidence > 0
    assert result.validation_errors == []


def test_graph_handles_empty_input_without_calling_llm():
    class UnusedProvider:
        name = 'unused'
        model = 'unused'

        def complete_json(self, *a, **k):
            raise AssertionError('must not be called for empty input')

    result = run_analysis_graph(UnusedProvider(), '', '')
    assert result.overall_confidence == 0.0
    assert any('No complaint or document text' in e for e in result.validation_errors)


def test_graph_retries_once_then_falls_back_on_malformed_json():
    class MalformedThenNeverCalledAgain:
        name = 'malformed'
        model = 'malformed-model'
        calls = 0

        def complete_json(self, *a, stage, **k):
            self.calls += 1
            if stage == 'extraction':
                return 'not valid json'
            return json.dumps(FakeLLMProvider.STAGE_RESPONSES[stage])

    provider = MalformedThenNeverCalledAgain()
    result = run_analysis_graph(provider, 'some complaint text', '')

    # 2 attempts for the failing extraction stage, 1 each for the rest
    assert provider.calls == 5
    assert any('extraction' in e and 'malformed' in e for e in result.validation_errors)
    # A failed stage falls back to a safe default rather than persisting garbage
    assert result.extraction.extracted.customer_name is None


def test_graph_retries_once_then_falls_back_on_invalid_enum_value():
    class BadEnumProvider:
        name = 'bad-enum'
        model = 'bad-enum-model'

        def complete_json(self, *a, stage, **k):
            if stage == 'risk':
                return json.dumps({'risk_level': 'SUPER_DUPER_BAD', 'rationale': 'x', 'confidence': 0.9})
            return json.dumps(FakeLLMProvider.STAGE_RESPONSES[stage])

    result = run_analysis_graph(BadEnumProvider(), 'some complaint text', '')
    assert result.risk.risk_level == RiskLevel.MODERATE  # safe default, never crashes
    assert any('risk' in e for e in result.validation_errors)


@pytest.mark.parametrize(
    'exc',
    [
        LLMTimeoutError('timeout'),
        LLMRateLimitError('rate limited'),
        LLMAuthError('bad key'),
        LLMResponseError('empty response'),
        LLMProviderError('generic provider error'),
    ],
)
def test_graph_never_raises_regardless_of_provider_error_type(exc):
    result = run_analysis_graph(RaisingProvider(exc), 'some complaint text', '')
    assert isinstance(result, AIAnalysisResult)
    assert result.overall_confidence == 0.0
    assert len(result.validation_errors) == 4  # every LLM stage failed gracefully


def test_classification_result_rejects_uncontrolled_category():
    with pytest.raises(Exception):
        ClassificationResult(category='Not A Real Category', severity='Major', confidence=0.5, evidence='x')


# --- Analysis persistence + human-in-the-loop workflow --------------------------


def test_analyze_does_not_overwrite_user_entered_complaint_fields(submitter_auth, reviewer_auth):
    """The core Phase 3 requirement: AI suggestions must never blindly
    overwrite what a human already entered."""
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']

    response = client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
    assert response.status_code == 200, response.text

    refreshed = client.get(f'/api/complaints/{complaint_id}', headers=auth_headers(reviewer_auth)).json()
    assert refreshed['customer_name'] == VALID_PAYLOAD['customer_name']
    assert refreshed['product_name'] == VALID_PAYLOAD['product_name']
    assert refreshed['batch_lot_number'] == VALID_PAYLOAD['batch_lot_number']
    # Only the workflow marker moves — no business field was silently changed
    assert refreshed['status'] == 'AI_ANALYZED'


def test_analyze_response_is_labeled_as_suggestion_with_structured_fields(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    response = client.post(f'/api/complaints/{created["id"]}/analyze', headers=auth_headers(reviewer_auth))
    body = response.json()

    assert body['label'] == 'AI SUGGESTION'
    assert body['classification'] == 'Product Defect - Discoloration'
    assert body['severity'] == 'Major'
    assert body['risk_level'] == 'High'
    assert body['recommendation'] == 'QA review required'
    assert body['model_name'] == 'fake-model'
    assert body['provider'] == 'fake-provider'
    assert body['analysis_version'] == 'v1'
    assert 'extracted_fields' in body
    assert body['extracted_fields']['customer_name'] == 'Apollo Pharmacy'
    assert 'manufacturing_date' in body['uncertain_fields']


def test_reviewer_accepts_suggestion_via_existing_patch_endpoint(submitter_auth, reviewer_auth):
    """Accept/modify is implemented by reusing the existing PATCH endpoint —
    no new route — the reviewer copies whichever AI-suggested value they
    agree with into the real complaint fields."""
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    analyze_body = client.post(
        f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth)
    ).json()

    accept_response = client.patch(
        f'/api/complaints/{complaint_id}',
        json={'complaint_category': analyze_body['classification']},
        headers=auth_headers(reviewer_auth),
    )
    assert accept_response.status_code == 200
    assert accept_response.json()['complaint_category'] == 'Product Defect - Discoloration'


def test_ai_analysis_persisted_with_provider_and_version(submitter_auth, reviewer_auth):
    from app.database.config import SessionLocal
    from app.models.ai_analysis import AIAnalysis

    created = _create_complaint(submitter_auth)
    client.post(f'/api/complaints/{created["id"]}/analyze', headers=auth_headers(reviewer_auth))

    db = SessionLocal()
    try:
        row = db.query(AIAnalysis).filter(AIAnalysis.complaint_id == created['id']).first()
        assert row is not None
        assert row.provider == 'fake-provider'
        assert row.analysis_version == 'v1'
        assert row.severity == 'Major'
        assert row.risk_level == 'High'
        assert row.evidence_summary
        stored = json.loads(row.extracted_data)
        assert stored['label'] == 'AI SUGGESTION'
    finally:
        db.close()


# --- Commit protection: AI must never auto-commit --------------------------------


def test_analyze_never_changes_status_to_committed(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']

    for _ in range(3):
        response = client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
        assert response.status_code == 200
        assert response.json()['status'] != 'COMMITTED'

    final = client.get(f'/api/complaints/{complaint_id}', headers=auth_headers(reviewer_auth)).json()
    assert final['status'] == 'AI_ANALYZED'


def test_commit_requires_a_separate_explicit_authorized_call(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))

    analyzed = client.get(f'/api/complaints/{complaint_id}', headers=auth_headers(reviewer_auth)).json()
    assert analyzed['status'] == 'AI_ANALYZED'

    # Commit is rejected until the human explicitly marks the complaint ready
    premature_commit = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))
    assert premature_commit.status_code == 409

    ready_response = client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(reviewer_auth))
    assert ready_response.status_code == 200
    assert ready_response.json()['status'] == 'READY_TO_COMMIT'

    commit_response = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))
    assert commit_response.status_code == 200
    assert commit_response.json()['db_status'] == 'COMMITTED'


def test_submitter_cannot_trigger_analysis_or_commit(submitter_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']

    analyze_response = client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(submitter_auth))
    assert analyze_response.status_code == 403

    commit_response = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(submitter_auth))
    assert commit_response.status_code == 403


# --- Graceful degradation when the AI provider is unavailable -------------------


def test_analyze_returns_controlled_error_when_provider_config_missing(submitter_auth, reviewer_auth, monkeypatch):
    def _broken_provider():
        raise LLMConfigError('GROQ_API_KEY is not configured')

    monkeypatch.setattr(ai_service, 'get_llm_provider', _broken_provider)

    created = _create_complaint(submitter_auth)
    response = client.post(f'/api/complaints/{created["id"]}/analyze', headers=auth_headers(reviewer_auth))

    assert response.status_code == 503
    assert 'GROQ_API_KEY' not in response.text  # no internal config detail leaked
    assert response.json()['detail']

    # The complaint itself is untouched by the failed attempt
    refreshed = client.get(f'/api/complaints/{created["id"]}', headers=auth_headers(reviewer_auth)).json()
    assert refreshed['status'] == 'PENDING_TRIAGE'


def test_commit_rejected_when_ai_never_succeeded(submitter_auth, reviewer_auth, monkeypatch):
    """Under the 5-state workflow, commit requires an explicit human
    READY_TO_COMMIT gate, reachable only via a successful AI_ANALYZED state.
    So when AI is completely unavailable, commit is correctly rejected
    (409) rather than silently skipping review — this supersedes the
    earlier Phase 3 behavior where commit best-effort auto-analyzed and was
    never blocked by AI availability; the new explicit workflow requires
    that trade-off."""

    def _broken_provider():
        raise LLMConfigError('not configured')

    monkeypatch.setattr(ai_service, 'get_llm_provider', _broken_provider)

    created = _create_complaint(submitter_auth)
    response = client.post(f'/api/complaints/{created["id"]}/commit', headers=auth_headers(reviewer_auth))

    assert response.status_code == 409
    refreshed = client.get(f'/api/complaints/{created["id"]}', headers=auth_headers(reviewer_auth)).json()
    assert refreshed['status'] == 'PENDING_TRIAGE'


def test_analyze_never_returns_a_raw_stack_trace_or_api_key(submitter_auth, reviewer_auth, monkeypatch):
    def _broken_provider():
        raise LLMConfigError('super-secret-value-should-not-leak')

    monkeypatch.setattr(ai_service, 'get_llm_provider', _broken_provider)
    created = _create_complaint(submitter_auth)
    response = client.post(f'/api/complaints/{created["id"]}/analyze', headers=auth_headers(reviewer_auth))

    assert 'super-secret-value-should-not-leak' not in response.text
    assert 'Traceback' not in response.text
