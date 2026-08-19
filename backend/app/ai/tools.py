"""Copilot field whitelist + intent parser.

This replaces the old fragile keyword-matching parser (which only matched a
handful of hardcoded example phrases and was never actually wired to the
backend route) with a real LLM-backed one, reusing the same provider
abstraction and retry/fallback machinery as the analysis graph.
"""

from app.ai.llm_provider import LLMProvider, call_llm_stage
from app.ai.prompts import build_copilot_intent_prompt
from app.ai.state import CopilotIntent, CopilotIntentResult


def allowed_copilot_updates() -> set[str]:
    """Single source of truth for which complaint fields the Copilot may
    ever propose changing. Deliberately excludes `status` — status only ever
    moves through the dedicated /analyze, /commit, and DELETE endpoints,
    same as manual edits via PATCH."""
    return {
        'source',
        'customer_name',
        'product_type',
        'product_name',
        'product_strength_grade',
        'batch_lot_number',
        'affected_quantity',
        'manufacturing_date',
        'expiry_date',
        'originating_site',
        'impacted_npm',
        'complaint_category',
        'complaint_description',
        'severity',
        'suggested_next_action',
        'initial_risk_assessment',
    }


def parse_copilot_message(
    provider: LLMProvider,
    message: str,
    complaint_context: str,
    messages: list[str],
    errors: list[str],
) -> CopilotIntentResult:
    """Parses a Copilot chat message into a structured, validated intent.
    Never raises — a provider failure or malformed response falls back to
    CLARIFICATION_NEEDED (never to an update), same retry-then-fallback
    pattern used by the analysis graph."""
    system_prompt = build_copilot_intent_prompt(sorted(allowed_copilot_updates()))
    user_prompt = f'Current complaint data:\n"""\n{complaint_context}\n"""\n\nUser message: "{message}"'

    return call_llm_stage(
        provider,
        stage='copilot_intent',
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        result_model=CopilotIntentResult,
        fallback=CopilotIntentResult(
            intent=CopilotIntent.CLARIFICATION_NEEDED,
            reasoning="I couldn't process that request right now. Could you rephrase it?",
        ),
        messages=messages,
        errors=errors,
    )
