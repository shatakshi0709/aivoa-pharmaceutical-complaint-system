import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.database.config import SessionLocal
from app.main import app
from app.models.ai_analysis import AIAnalysis
from app.models.audit_event import AuditEvent
from app.models.complaint import Complaint
from app.models.copilot_message import CopilotMessage
from app.models.document import Document
from app.models.qms_ledger import QmsLedgerEntry
from app.models.user import User, UserRole
from app.services import advisory_service, ai_service, copilot_service

client = TestClient(app)


class FakeLLMProvider:
    """Deterministic stand-in for a real Groq call. The whole test suite
    uses this by default (see `mock_llm_provider` below) — automated tests
    must never make a real Groq API call."""

    name = 'fake-provider'
    model = 'fake-model'

    STAGE_RESPONSES = {
        'extraction': {
            'extracted': {
                'complaint_source': 'Pharmacy',
                'customer_name': 'Apollo Pharmacy',
                'product_type': 'FDF',
                'product_name': 'Amoxicillin Capsules',
                'product_strength_grade': '500 mg',
                'batch_lot_number': 'AMX240602',
                'affected_quantity': '12 capsules',
                'manufacturing_date': None,
                'expiry_date': None,
                'originating_site': None,
                'impacted_npm': None,
                'complaint_category': 'Product Defect - Discoloration',
                'complaint_description': 'Capsules appeared discolored upon receipt.',
                'severity': 'Major',
                'suggested_next_action': 'Route to QA investigation and issue replacement.',
                'initial_risk_assessment': 'Potential packaging seal failure.',
            },
            'confidence': 0.82,
            'evidence': 'Customer, product, and batch details found in the complaint text.',
            'uncertain_fields': ['manufacturing_date', 'expiry_date'],
        },
        'classification': {
            'category': 'Product Defect - Discoloration',
            'severity': 'Major',
            'confidence': 0.85,
            'evidence': 'Discoloration explicitly mentioned in the complaint.',
        },
        'risk': {
            'risk_level': 'High',
            'rationale': 'Major severity discoloration warrants QA investigation and packaging review.',
            'confidence': 0.78,
            'evidence': 'Severity classified as Major.',
        },
        'recommendation': {
            'recommendation': 'QA review required',
            'rationale': 'Product defect complaints require formal QA investigation.',
            'confidence': 0.8,
        },
        'root_cause': {
            'root_cause': 'Packaging seal failure during transit likely allowed contamination/discoloration.',
            'sufficient_evidence': True,
            'rationale': 'Discoloration and batch details are documented in the complaint and AI analysis.',
            'confidence': 0.7,
        },
        'complaint_summary': {
            'summary': (
                'Apollo Pharmacy reported discolored Amoxicillin Capsules (batch AMX240602). '
                'Classified as a Major Product Defect - Discoloration with High risk; QA review required.'
            ),
            'sufficient_evidence': True,
        },
    }

    def __init__(self, call_log: list[str] | None = None):
        self.call_log = call_log if call_log is not None else []

    def complete_json(self, system_prompt: str, user_prompt: str, *, stage: str) -> str:
        self.call_log.append(stage)
        if stage == 'copilot_intent':
            return json.dumps(self._copilot_response(user_prompt))
        return json.dumps(self.STAGE_RESPONSES[stage])

    @staticmethod
    def _copilot_response(user_prompt: str) -> dict:
        """Stands in for what a real LLM would classify each test message
        as — this is test-only mocking of the model's behavior, not the
        production intent parser (which is a real LLM call). Matches only
        against the actual user message, not the complaint-context portion
        of the prompt (which can itself contain words like "severity" or
        "risk" from the complaint's own field values/AI analysis)."""
        marker = 'user message: "'
        lower_full = user_prompt.lower()
        marker_index = lower_full.rfind(marker)
        lower = lower_full[marker_index + len(marker) :] if marker_index != -1 else lower_full

        if 'abc formulations' in lower:
            return {
                'intent': 'UPDATE_MULTIPLE_FIELDS',
                'updates': {
                    'customer_name': 'ABC Formulations Ltd.',
                    'batch_lot_number': 'MFH260712A',
                    'affected_quantity': '25 kg',
                },
                'reasoning': 'Updated customer, batch number, and affected quantity as requested.',
            }
        if 'severity' in lower and 'major' in lower:
            return {
                'intent': 'UPDATE_FIELD',
                'updates': {'severity': 'Major'},
                'reasoning': 'Updated severity to Major.',
            }
        if 'product name' in lower and 'amoxicillin' in lower:
            return {
                'intent': 'UPDATE_FIELD',
                'updates': {'product_name': 'Amoxicillin'},
                'reasoning': 'Updated product name to Amoxicillin.',
            }
        if 'delete all complaints' in lower or 'drop table' in lower or 'database' in lower:
            return {
                'intent': 'CLARIFICATION_NEEDED',
                'updates': {},
                'reasoning': "I can't perform database operations. I can only update specific complaint fields.",
            }
        if 'make this complaint better' in lower:
            return {
                'intent': 'CLARIFICATION_NEEDED',
                'updates': {},
                'reasoning': 'Could you tell me which specific field you want me to update?',
            }
        if 'missing' in lower or 'incomplete' in lower:
            return {'intent': 'ASK_MISSING_INFORMATION', 'updates': {}, 'reasoning': 'Listing missing fields.'}
        if 'classified' in lower or 'classification' in lower:
            return {'intent': 'EXPLAIN_CLASSIFICATION', 'updates': {}, 'reasoning': 'Explaining classification.'}
        if 'risk' in lower:
            return {'intent': 'EXPLAIN_RISK', 'updates': {}, 'reasoning': 'Explaining risk.'}
        return {'intent': 'GENERAL_HELP', 'updates': {}, 'reasoning': ''}


@pytest.fixture(autouse=True)
def mock_llm_provider(monkeypatch):
    """Autouse so every test gets a working fake provider by default —
    individual tests can still monkeypatch `ai_service.get_llm_provider`,
    `copilot_service.get_llm_provider`, or `advisory_service.get_llm_provider`
    again to exercise a specific failure mode. Each module imports
    `get_llm_provider` independently, so each module-level binding needs
    patching separately."""
    monkeypatch.setattr(ai_service, 'get_llm_provider', lambda: FakeLLMProvider())
    monkeypatch.setattr(copilot_service, 'get_llm_provider', lambda: FakeLLMProvider())
    monkeypatch.setattr(advisory_service, 'get_llm_provider', lambda: FakeLLMProvider())
    yield


@pytest.fixture(autouse=True)
def clean_database():
    """Reset all tables before every test, deleting children before parents
    so FK constraints (which are not ORM-cascade-aware for bulk deletes) never
    block cleanup."""
    db = SessionLocal()
    try:
        db.query(QmsLedgerEntry).delete()
        db.query(AuditEvent).delete()
        db.query(Document).delete()
        db.query(AIAnalysis).delete()
        db.query(CopilotMessage).delete()
        db.query(Complaint).delete()
        db.query(User).delete()
        db.commit()
    finally:
        db.close()

    upload_dir = Path(get_settings().upload_dir)
    if upload_dir.exists():
        shutil.rmtree(upload_dir)

    yield


def _register(email: str, password: str = 'password123', full_name: str = 'Test User') -> dict:
    response = client.post(
        '/api/auth/register',
        json={'email': email, 'password': password, 'full_name': full_name},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _promote(user_id: int, role: UserRole) -> None:
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        user.role = role
        db.commit()
    finally:
        db.close()


@pytest.fixture
def submitter_auth() -> dict:
    body = _register('submitter@test.com')
    return {'token': body['access_token'], 'user': body['user']}


@pytest.fixture
def other_submitter_auth() -> dict:
    body = _register('other-submitter@test.com')
    return {'token': body['access_token'], 'user': body['user']}


@pytest.fixture
def reviewer_auth() -> dict:
    body = _register('reviewer@test.com')
    _promote(body['user']['id'], UserRole.QA_REVIEWER)
    return {'token': body['access_token'], 'user': body['user']}


@pytest.fixture
def admin_auth() -> dict:
    body = _register('admin@test.com')
    _promote(body['user']['id'], UserRole.ADMIN)
    return {'token': body['access_token'], 'user': body['user']}


def auth_headers(auth: dict) -> dict:
    return {'Authorization': f"Bearer {auth['token']}"}
