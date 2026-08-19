import { useState } from 'react';
import { useDispatch } from 'react-redux';
import { updateComplaintRecord } from '../store/complaintSlice';
import { useAuth } from '../auth/AuthContext';

export interface AIAnalysis {
  complaint_id: number;
  analysis_id: number;
  label: string;
  classification: string | null;
  severity: string | null;
  risk_assessment: string | null;
  risk_level: string | null;
  recommendation: string | null;
  confidence: string | null;
  evidence_summary: string;
  model_name: string;
  provider: string;
  analysis_version: string;
  extracted_fields: Record<string, string | null>;
  uncertain_fields: string[];
  status: string;
  validation_errors: string[];
  messages: string[];
  created_at?: string;
}

interface Props {
  complaintId: number | null;
  aiAnalysis: AIAnalysis | null;
  aiLoading: boolean;
  aiError: string | null;
  onRetry: () => void;
  extractionFieldLabels: Record<string, string>;
}

const FIELD_TO_COMPLAINT_FIELD: Record<string, 'complaint_category' | 'severity' | 'initial_risk_assessment' | 'suggested_next_action'> = {
  classification: 'complaint_category',
  severity: 'severity',
  risk_assessment: 'initial_risk_assessment',
  recommendation: 'suggested_next_action',
};

function AIReviewPanel({ complaintId, aiAnalysis, aiLoading, aiError, onRetry, extractionFieldLabels }: Props) {
  const dispatch = useDispatch();
  const { user } = useAuth();
  const [dismissed, setDismissed] = useState<Set<string>>(new Set());
  const [editedValues, setEditedValues] = useState<Record<string, string>>({});
  const [applying, setApplying] = useState<string | null>(null);

  const canReview = user?.role === 'QA_REVIEWER' || user?.role === 'ADMIN';

  const applyField = async (key: string, complaintField: string, value: string, reviewAction: 'accept' | 'modify') => {
    if (!complaintId) return;
    setApplying(key);
    try {
      await dispatch(
        (updateComplaintRecord as any)({ id: complaintId, payload: { [complaintField]: value }, reviewAction }),
      );
    } finally {
      setApplying(null);
    }
  };

  // Reject dismisses instantly (unchanged UX) — the audit record is fired
  // in the background rather than awaited, since nothing visible depends
  // on it and there's nothing to roll back if it's slow.
  const rejectSuggestion = (key: string, complaintField: string) => {
    setDismissed((prev) => new Set(prev).add(key));
    if (complaintId) {
      dispatch(
        (updateComplaintRecord as any)({
          id: complaintId,
          payload: {},
          reviewAction: 'reject',
          rejectedField: complaintField,
        }),
      );
    }
  };

  if (aiLoading) {
    return (
      <div className="ai-review-box full-width" style={{ marginTop: 20 }}>
        <p className="empty-state">Running AI analysis...</p>
      </div>
    );
  }

  if (aiError) {
    return (
      <div className="ai-review-box full-width" style={{ marginTop: 20 }}>
        <div className="error-box">AI analysis failed: {aiError}</div>
        <button className="secondary-btn" onClick={onRetry}>
          Retry Analysis
        </button>
      </div>
    );
  }

  if (!aiAnalysis) {
    return (
      <div className="ai-review-box full-width" style={{ marginTop: 20 }}>
        <p className="empty-state">No AI analysis yet. Run "Analyze with AI" to get AI-assisted suggestions.</p>
      </div>
    );
  }

  const suggestionCards: Array<{ key: string; label: string; value: string | null; confidence?: string }> = [
    { key: 'classification', label: 'Classification', value: aiAnalysis.classification },
    { key: 'severity', label: 'Severity', value: aiAnalysis.severity },
    { key: 'risk_assessment', label: 'Risk Rationale', value: aiAnalysis.risk_assessment },
    { key: 'recommendation', label: 'Recommendation', value: aiAnalysis.recommendation },
  ];

  return (
    <div className="ai-review-box full-width" style={{ marginTop: 20 }}>
      <div className="section-header">
        <h3 className="section-title">AI Review</h3>
        <span className="badge ai-suggestion-badge">AI SUGGESTED — Not a final decision</span>
      </div>

      {(aiAnalysis.validation_errors || []).length > 0 && (
        <div className="error-box">
          Some AI stages were unavailable and used a conservative default: {aiAnalysis.validation_errors.join('; ')}
        </div>
      )}

      <p className="ai-meta">
        Model: {aiAnalysis.model_name} ({aiAnalysis.provider}, {aiAnalysis.analysis_version})
        {aiAnalysis.created_at && ` · ${new Date(aiAnalysis.created_at).toLocaleString()}`}
        {aiAnalysis.confidence && ` · Overall confidence: ${aiAnalysis.confidence}`}
      </p>

      {aiAnalysis.risk_level && (
        <p className="ai-meta">
          Risk level: <strong>{aiAnalysis.risk_level}</strong>
        </p>
      )}

      {aiAnalysis.evidence_summary && <p className="ai-evidence">Evidence: {aiAnalysis.evidence_summary}</p>}

      <div className="review-grid">
        {suggestionCards.map(({ key, label, value }) => {
          if (!value || dismissed.has(key)) return null;
          const editValue = editedValues[key] ?? value;
          const complaintField = FIELD_TO_COMPLAINT_FIELD[key];

          return (
            <div className="review-item" key={key}>
              <label>{label}</label>
              {canReview ? (
                <>
                  <input
                    value={editValue}
                    onChange={(e) => setEditedValues((prev) => ({ ...prev, [key]: e.target.value }))}
                  />
                  <div className="review-actions">
                    <button
                      className="link-btn"
                      disabled={applying === key}
                      onClick={() => applyField(key, complaintField, editValue, editValue === value ? 'accept' : 'modify')}
                    >
                      {applying === key ? 'Applying...' : editValue === value ? 'Accept' : 'Apply Modified'}
                    </button>
                    <button className="link-btn danger" onClick={() => rejectSuggestion(key, complaintField)}>
                      Reject
                    </button>
                  </div>
                </>
              ) : (
                <p>{value}</p>
              )}
            </div>
          );
        })}
      </div>

      {Object.keys(aiAnalysis.extracted_fields || {}).length > 0 && (
        <div className="extracted-fields-section">
          <h4 className="section-title">AI-Extracted Fields</h4>
          <ul className="extracted-fields-list">
            {Object.entries(aiAnalysis.extracted_fields)
              .filter(([, value]) => value)
              .map(([field, value]) => {
                const dismissKey = `extract:${field}`;
                if (dismissed.has(dismissKey)) return null;
                const label = extractionFieldLabels[field] || field;
                const isUncertain = (aiAnalysis.uncertain_fields || []).includes(field);

                return (
                  <li key={field} className="extracted-field-row">
                    <span>
                      <strong>{label}:</strong> {value}
                      {isUncertain && <span className="uncertain-pill">uncertain</span>}
                    </span>
                    {canReview && (
                      <span className="review-actions">
                        <button
                          className="link-btn"
                          disabled={applying === dismissKey}
                          onClick={() => applyField(dismissKey, field, value as string, 'accept')}
                        >
                          {applying === dismissKey ? 'Applying...' : 'Accept'}
                        </button>
                        <button
                          className="link-btn danger"
                          onClick={() => rejectSuggestion(dismissKey, field)}
                        >
                          Reject
                        </button>
                      </span>
                    )}
                  </li>
                );
              })}
          </ul>
        </div>
      )}

      <p className="ai-disclaimer">
        AI output is advisory and does not constitute a final regulatory decision. A QA reviewer must accept,
        modify, or reject each suggestion, then commit manually.
      </p>
    </div>
  );
}

export default AIReviewPanel;
