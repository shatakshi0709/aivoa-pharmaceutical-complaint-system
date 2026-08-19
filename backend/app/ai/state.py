import enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ComplaintCategory(str, enum.Enum):
    PRODUCT_DEFECT_DISCOLORATION = 'Product Defect - Discoloration'
    FOREIGN_MATTER_CONTAMINATION = 'Foreign Matter Contamination'
    PACKAGING_DEFECT = 'Packaging Defect'
    LABELING_ISSUE = 'Labeling Issue'
    STABILITY_CONCERN = 'Stability Concern'
    PROCESS_DEVIATION = 'Process Deviation'
    OTHER = 'Other'


class SeverityLevel(str, enum.Enum):
    MINOR = 'Minor'
    MODERATE = 'Moderate'
    MAJOR = 'Major'
    CRITICAL = 'Critical'


class RiskLevel(str, enum.Enum):
    LOW = 'Low'
    MODERATE = 'Moderate'
    HIGH = 'High'
    CRITICAL = 'Critical'


class RecommendationCategory(str, enum.Enum):
    REQUEST_ADDITIONAL_INFORMATION = 'Request additional information'
    QA_REVIEW_REQUIRED = 'QA review required'
    BATCH_INVESTIGATION = 'Batch investigation'
    MANUFACTURING_INVESTIGATION = 'Manufacturing investigation'
    MEDICAL_SAFETY_ESCALATION = 'Medical/safety escalation'
    PRODUCT_QUALITY_INVESTIGATION = 'Product quality investigation'


class ComplaintExtraction(BaseModel):
    complaint_source: str | None = None
    customer_name: str | None = None
    product_type: str | None = None
    product_name: str | None = None
    product_strength_grade: str | None = None
    batch_lot_number: str | None = None
    affected_quantity: str | None = None
    manufacturing_date: str | None = None
    expiry_date: str | None = None
    originating_site: str | None = None
    impacted_npm: str | None = None
    complaint_category: str | None = None
    complaint_description: str | None = None
    severity: str | None = None
    suggested_next_action: str | None = None
    initial_risk_assessment: str | None = None


class ExtractionResult(BaseModel):
    """Structured, validated output of the extraction stage. Always a
    suggestion — nothing here is written to the complaint record until a
    human reviewer explicitly applies it."""

    extracted: ComplaintExtraction = Field(default_factory=ComplaintExtraction)
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    evidence: str = ''
    uncertain_fields: list[str] = Field(default_factory=list)


class ClassificationResult(BaseModel):
    category: ComplaintCategory = ComplaintCategory.OTHER
    severity: SeverityLevel = SeverityLevel.MODERATE
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    evidence: str = ''


class RiskAssessmentResult(BaseModel):
    risk_level: RiskLevel = RiskLevel.MODERATE
    rationale: str = ''
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    evidence: str = ''


class RecommendationResult(BaseModel):
    recommendation: RecommendationCategory = RecommendationCategory.QA_REVIEW_REQUIRED
    rationale: str = ''
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)


ANALYSIS_VERSION = 'v1'


class AIAnalysisResult(BaseModel):
    """Final, validated, structured output of the analysis graph. This is
    what gets persisted and returned to the API — never accepted/persisted
    as raw unvalidated LLM JSON. Always advisory: an AI SUGGESTION for a
    human QA reviewer, never a final regulatory decision."""

    model_config = ConfigDict(protected_namespaces=())

    label: Literal['AI SUGGESTION'] = 'AI SUGGESTION'
    extraction: ExtractionResult = Field(default_factory=ExtractionResult)
    classification: ClassificationResult = Field(default_factory=ClassificationResult)
    risk: RiskAssessmentResult = Field(default_factory=RiskAssessmentResult)
    recommendation: RecommendationResult = Field(default_factory=RecommendationResult)
    overall_confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    evidence_summary: str = ''
    model_name: str
    provider: str
    analysis_version: str = ANALYSIS_VERSION
    messages: list[str] = Field(default_factory=list)
    validation_errors: list[str] = Field(default_factory=list)


# Backwards-compatible alias: Phase 1/2 code referred to the extraction shape
# directly as the graph's "extracted_complaint". Kept as a plain re-export
# rather than a second definition.
GraphExtraction = ComplaintExtraction


class CopilotIntent(str, enum.Enum):
    UPDATE_FIELD = 'UPDATE_FIELD'
    UPDATE_MULTIPLE_FIELDS = 'UPDATE_MULTIPLE_FIELDS'
    ASK_MISSING_INFORMATION = 'ASK_MISSING_INFORMATION'
    EXPLAIN_CLASSIFICATION = 'EXPLAIN_CLASSIFICATION'
    EXPLAIN_RISK = 'EXPLAIN_RISK'
    GENERAL_HELP = 'GENERAL_HELP'
    CLARIFICATION_NEEDED = 'CLARIFICATION_NEEDED'


class RootCauseResult(BaseModel):
    """Advisory-only root cause suggestion (bonus feature). Never written to
    the complaint record automatically — a human reviewer remains
    responsible for accepting, editing, or discarding it."""

    root_cause: str = ''
    sufficient_evidence: bool = False
    rationale: str = ''
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)


class ComplaintSummaryResult(BaseModel):
    """Advisory-only, user-facing complaint summary (bonus feature). Distinct
    from `AIAnalysisResult.evidence_summary`, which is a short internal
    justification for the analysis stages, not a reviewer-facing summary."""

    summary: str = ''
    sufficient_evidence: bool = False


class CopilotIntentResult(BaseModel):
    """Structured, validated output of the Copilot's intent parser. `updates`
    is whatever the model proposed — the caller (app/services/copilot_service.py)
    still hard-filters it against the field whitelist and the existing
    ComplaintUpdate schema before anything is ever applied, so this model
    being permissive about key names is not itself a safety boundary."""

    intent: CopilotIntent = CopilotIntent.CLARIFICATION_NEEDED
    updates: dict[str, str] = Field(default_factory=dict)
    reasoning: str = ''
