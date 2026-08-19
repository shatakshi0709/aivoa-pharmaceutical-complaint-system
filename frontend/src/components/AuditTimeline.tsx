import { useEffect, useState } from 'react';
import complaintApi from '../services/complaintApi';

export interface AuditEvent {
  id: number;
  complaint_id: number;
  actor_user_id: number | null;
  actor_name: string | null;
  event_type: string;
  details: Record<string, unknown>;
  created_at: string;
}

interface Props {
  complaintId: number | null;
  refreshToken?: number;
}

const EVENT_LABELS: Record<string, string> = {
  COMPLAINT_CREATED: 'Complaint Created',
  DOCUMENT_UPLOADED: 'Document Uploaded',
  DOCUMENT_EXTRACTION_COMPLETED: 'PDF Text Extraction Completed',
  AI_PROCESSING_STARTED: 'AI Analysis Started',
  AI_ANALYSIS_COMPLETED: 'AI Analysis Completed',
  FIELD_UPDATED: 'Field Updated',
  COPILOT_UPDATE: 'Copilot Update',
  HUMAN_REVIEW: 'AI Suggestion Reviewed',
  READY_FOR_COMMIT: 'Marked Ready to Commit',
  QMS_COMMITTED: 'Committed to QMS Ledger',
};

function describeEvent(event: AuditEvent): string {
  const details = event.details || {};
  switch (event.event_type) {
    case 'COMPLAINT_CREATED':
      return `Source: ${details.source ?? 'n/a'}`;
    case 'DOCUMENT_UPLOADED':
      return `${details.filename ?? 'document'}`;
    case 'DOCUMENT_EXTRACTION_COMPLETED':
      return `Status: ${details.status ?? 'n/a'}`;
    case 'AI_ANALYSIS_COMPLETED':
      return [details.classification, details.severity, details.risk_level ? `Risk: ${details.risk_level}` : null]
        .filter(Boolean)
        .join(' · ');
    case 'FIELD_UPDATED':
    case 'COPILOT_UPDATE': {
      const fields = details.fields_changed as string[] | undefined;
      return fields ? `Changed: ${fields.join(', ')}` : '';
    }
    case 'HUMAN_REVIEW': {
      const fields = details.fields_changed as string[] | undefined;
      const action = details.review_action as string | undefined;
      return `${action ? action[0].toUpperCase() + action.slice(1) : 'Reviewed'}${fields ? ` — ${fields.join(', ')}` : ''}`;
    }
    case 'QMS_COMMITTED':
      return details.ledger_reference ? `Ledger ID: ${details.ledger_reference}` : '';
    default:
      return '';
  }
}

function AuditTimeline({ complaintId, refreshToken }: Props) {
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    if (!complaintId) {
      setEvents([]);
      return;
    }
    setLoading(true);
    setError(null);
    complaintApi
      .getAuditHistory(complaintId)
      .then((body: { items: AuditEvent[] }) => setEvents(body.items))
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  }, [complaintId, refreshToken]);

  if (!complaintId) return null;

  return (
    <div className="audit-timeline-section">
      <div className="section-header">
        <h3 className="section-title">Audit History</h3>
        <button
          type="button"
          className="collapse-toggle-btn"
          onClick={() => setExpanded((prev) => !prev)}
          aria-expanded={expanded}
        >
          {expanded ? 'Hide' : 'Show'}
        </button>
      </div>

      {expanded && (
        <>
          {error && <div className="error-box">{error}</div>}

          {loading ? (
            <p className="empty-state">Loading audit history...</p>
          ) : events.length === 0 ? (
            <p className="empty-state">No audit events yet.</p>
          ) : (
            <div className="audit-timeline-scroll">
              <ul className="audit-timeline-list">
                {events.map((event) => (
                  <li key={event.id} className="audit-timeline-item">
                    <div className="audit-timeline-marker" />
                    <div className="audit-timeline-content">
                      <div className="audit-timeline-header">
                        <strong>{EVENT_LABELS[event.event_type] || event.event_type}</strong>
                        <span className="audit-timeline-timestamp">{new Date(event.created_at).toLocaleString()}</span>
                      </div>
                      <div className="audit-timeline-meta">
                        {event.actor_name && <span>{event.actor_name}</span>}
                        {describeEvent(event) && <span> · {describeEvent(event)}</span>}
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </div>
  );
}

export default AuditTimeline;
