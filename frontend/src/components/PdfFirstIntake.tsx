import { useRef, useState, type ChangeEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { useDispatch } from 'react-redux';
import { createComplaint, analyzeComplaintAction } from '../store/complaintSlice';
import { uploadDocument } from '../services/documentApi';
import { useAuth } from '../auth/AuthContext';

const MAX_CLIENT_SIZE_MB = 10;

// Only the 7 fields the existing complaint-creation schema requires
// (ComplaintCreate/ComplaintBase) get a placeholder — nothing else is
// invented. These are overwritten by the reviewer via the existing
// Accept/Modify suggestion workflow in AIReviewPanel, exactly like any
// other AI-suggested field.
const DRAFT_COMPLAINT_PAYLOAD = {
  source: 'Other',
  customer_name: 'Pending PDF extraction',
  product_type: 'FDF',
  product_name: 'Pending PDF extraction',
  product_strength_grade: 'Pending PDF extraction',
  batch_lot_number: 'Pending PDF extraction',
  affected_quantity: 'Pending PDF extraction',
};

type Stage = 'idle' | 'creating' | 'uploading' | 'analyzing';

const STAGE_LABELS: Record<Stage, string> = {
  idle: 'Upload PDF',
  creating: 'Creating complaint...',
  uploading: 'Uploading document...',
  analyzing: 'Analyzing complaint...',
};

function PdfFirstIntake() {
  const dispatch = useDispatch();
  const navigate = useNavigate();
  const { user } = useAuth();
  const inputRef = useRef<HTMLInputElement>(null);
  const [stage, setStage] = useState<Stage>('idle');
  const [error, setError] = useState<string | null>(null);

  // Matches the same canReview check used everywhere else (AIReviewPanel,
  // ComplaintForm) — /complaints/{id}/analyze is QA_REVIEWER/ADMIN-only on
  // the backend, so a SUBMITTER must never attempt that call.
  const canAnalyze = user?.role === 'QA_REVIEWER' || user?.role === 'ADMIN';

  const processing = stage !== 'idle';

  const validateClientSide = (file: File): string | null => {
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      return 'Only PDF files are accepted';
    }
    if (file.size > MAX_CLIENT_SIZE_MB * 1024 * 1024) {
      return `File exceeds the ${MAX_CLIENT_SIZE_MB}MB size limit`;
    }
    return null;
  };

  const handleChange = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file || processing) return;

    const validationError = validateClientSide(file);
    if (validationError) {
      setError(validationError);
      if (inputRef.current) inputRef.current.value = '';
      return;
    }

    setError(null);
    let createdComplaintId: number | null = null;
    try {
      setStage('creating');
      // Reuses the existing complaint-creation thunk/API exactly as the
      // manual form does — just with placeholder values instead of
      // hand-typed ones.
      const complaint = await dispatch((createComplaint as any)(DRAFT_COMPLAINT_PAYLOAD)).unwrap();
      createdComplaintId = complaint.id;

      setStage('uploading');
      // Same uploadDocument() the existing DocumentUpload component uses.
      await uploadDocument(complaint.id, file);

      if (canAnalyze) {
        setStage('analyzing');
        // Same analyze thunk/API the existing "Analyze with AI" button uses —
        // runs the unmodified LangGraph workflow. /analyze is QA_REVIEWER/
        // ADMIN-only on the backend, so this step is skipped for a
        // SUBMITTER rather than attempting a call they're not permitted to
        // make — the uploaded document is still there for a reviewer to
        // analyze from the complaint detail page.
        await dispatch((analyzeComplaintAction as any)(complaint.id)).unwrap();
      }

      navigate(`/complaints/${complaint.id}`);
      return;
    } catch (err) {
      const message = typeof err === 'string' ? err : err instanceof Error ? err.message : 'Failed to process the PDF.';
      setError(
        createdComplaintId
          ? `${message} A draft complaint (#${createdComplaintId}) was already created — open it from the ` +
              'complaints list to continue, or upload/analyze again from there.'
          : message,
      );
    } finally {
      setStage('idle');
      if (inputRef.current) inputRef.current.value = '';
    }
  };

  return (
    <div className="pdf-first-intake">
      <div className="section-header">
        <h3 className="section-title">Start from Complaint PDF</h3>
      </div>
      <p className="pdf-first-hint">
        {canAnalyze
          ? 'Upload a complaint PDF to create a draft complaint, extract its contents with AI, and review the ' +
            'suggested fields — or fill in the form manually below.'
          : 'Upload a complaint PDF to create a draft complaint and attach the document — a QA reviewer will ' +
            'run AI analysis from there. Or fill in the form manually below.'}
      </p>

      {error && <div className="error-box">{error}</div>}

      <label className="secondary-btn upload-btn">
        {STAGE_LABELS[stage]}
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf,.pdf"
          onChange={handleChange}
          disabled={processing}
          hidden
        />
      </label>
    </div>
  );
}

export default PdfFirstIntake;
