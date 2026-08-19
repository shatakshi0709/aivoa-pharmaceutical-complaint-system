import { useDispatch, useSelector } from 'react-redux';
import { updateComplaintField, createComplaint, updateComplaintRecord, analyzeComplaintAction, markReadyAction, commitComplaintAction, resetComplaint } from '../store/complaintSlice';
import AIReviewPanel from './AIReviewPanel';
import { useAuth } from '../auth/AuthContext';

const EXTRACTION_FIELD_LABELS = {
  complaint_source: 'Complaint Source',
  customer_name: 'Customer Name',
  product_type: 'Product Type',
  product_name: 'Product Name',
  product_strength_grade: 'Product Strength / Grade',
  batch_lot_number: 'Batch / Lot Number',
  affected_quantity: 'Affected Quantity',
  manufacturing_date: 'Manufacturing Date',
  expiry_date: 'Expiry Date',
  originating_site: 'Originating Site / Block',
  impacted_npm: 'Impacted NPM',
  complaint_category: 'Complaint Category',
  complaint_description: 'Complaint Description',
  severity: 'Severity',
  suggested_next_action: 'Suggested Next Action',
  initial_risk_assessment: 'Initial Risk Assessment',
};

const complaintSources = ['Pharmacy', 'Email', 'Customer', 'Distributor', 'Other'];
const productTypes = ['API', 'FDF'];

function Field({ label, name, value, onChange, type = 'text', options = null, fullWidth = false, placeholder = '', readOnly = false, aiSuggested = false }) {
  return (
    <div className={`field ${fullWidth ? 'full-width' : ''} ${aiSuggested ? 'ai-field' : ''}`}>
      <label htmlFor={name}>{label} {aiSuggested && <span className="ai-pill">AI Suggested</span>}</label>
      {options ? (
        <select id={name} value={value} onChange={onChange} disabled={readOnly}>
          {options.map((option) => (
            <option key={option} value={option}>{option}</option>
          ))}
        </select>
      ) : (
        <input id={name} type={type} value={value || ''} placeholder={placeholder} onChange={onChange} readOnly={readOnly} />
      )}
    </div>
  );
}

function ComplaintForm() {
  const dispatch = useDispatch();
  const { user } = useAuth();
  const canReview = user?.role === 'QA_REVIEWER' || user?.role === 'ADMIN';
  const complaint = useSelector((state) => state.complaint.currentComplaint);
  const loading = useSelector((state) => state.complaint.loading);
  const error = useSelector((state) => state.complaint.error);
  const aiAnalysis = useSelector((state) => state.complaint.aiAnalysis);
  const aiLoading = useSelector((state) => state.complaint.aiLoading);
  const aiError = useSelector((state) => state.complaint.aiError);
  const markReadyLoading = useSelector((state) => state.complaint.markReadyLoading);
  const markReadyError = useSelector((state) => state.complaint.markReadyError);
  const commitLoading = useSelector((state) => state.complaint.commitLoading);
  const commitError = useSelector((state) => state.complaint.commitError);
  const commitConfirmation = useSelector((state) => state.complaint.commitConfirmation);

  const handleChange = (name) => (event) => {
    dispatch(updateComplaintField({ field: name, value: event.target.value }));
  };

  const handleSubmit = async () => {
    const payload = {
      source: complaint.source,
      customer_name: complaint.customer_name,
      product_type: complaint.product_type,
      product_name: complaint.product_name,
      product_strength_grade: complaint.product_strength_grade,
      batch_lot_number: complaint.batch_lot_number,
      affected_quantity: complaint.affected_quantity,
      manufacturing_date: complaint.manufacturing_date || undefined,
      expiry_date: complaint.expiry_date || undefined,
      originating_site: complaint.originating_site || undefined,
      impacted_npm: complaint.impacted_npm || undefined,
      complaint_category: complaint.complaint_category || undefined,
      complaint_description: complaint.complaint_description || undefined,
      severity: complaint.severity || undefined,
      suggested_next_action: complaint.suggested_next_action || undefined,
      initial_risk_assessment: complaint.initial_risk_assessment || undefined,
    };
    if (complaint.id) {
      dispatch(updateComplaintRecord({ id: complaint.id, payload }));
    } else {
      dispatch(createComplaint(payload));
    }
  };

  const handleAnalyze = async () => {
    if (!complaint.id) {
      alert('Please save the complaint first');
      return;
    }
    dispatch(analyzeComplaintAction(complaint.id));
  };

  const handleMarkReady = async () => {
    if (!complaint.id) {
      alert('Please save the complaint first');
      return;
    }
    dispatch(markReadyAction(complaint.id));
  };

  const handleCommit = async () => {
    if (!complaint.id) {
      alert('Complaint must be saved first');
      return;
    }
    const confirmed = window.confirm('Commit this complaint to the QMS Ledger? This action cannot be undone.');
    if (confirmed) {
      dispatch(commitComplaintAction(complaint.id));
    }
  };

  const handleNew = () => {
    dispatch(resetComplaint());
  };

  const hasRequiredFields = complaint.customer_name && complaint.product_name && complaint.batch_lot_number && complaint.affected_quantity;
  const isAiProcessing = complaint.status === 'AI_PROCESSING';
  const isAiAnalyzed = complaint.status === 'AI_ANALYZED';
  const isReadyToCommit = complaint.status === 'READY_TO_COMMIT';
  const isCommitted = complaint.status === 'COMMITTED';

  return (
    <div>
      <div className="section-header">
        <h2 className="section-title">Complaint Form</h2>
        <span className={`badge status-${complaint.status?.toLowerCase()}`}>{complaint.status}</span>
      </div>

      {error && <div className="error-box">{error}</div>}
      {markReadyError && <div className="error-box">Mark Ready Error: {markReadyError}</div>}
      {commitError && <div className="error-box">Commit Error: {commitError}</div>}
      {isCommitted && commitConfirmation?.ledgerReference && (
        <div className="commit-confirmation-box">
          <strong>Committed to QMS Ledger.</strong> Ledger ID: <code>{commitConfirmation.ledgerReference}</code>
          {commitConfirmation.committedAt && ` · ${new Date(commitConfirmation.committedAt).toLocaleString()}`}
        </div>
      )}

      <div className="form-grid">
        <div className="section-header full-width">
          <h3 className="section-title">Origin &amp; Customer Details</h3>
        </div>

        <Field label="Complaint Source" name="source" value={complaint.source} onChange={handleChange('source')} options={complaintSources} readOnly={isCommitted} />
        <Field label="Customer Name" name="customer_name" value={complaint.customer_name} onChange={handleChange('customer_name')} placeholder="Apollo Pharmacy" readOnly={isCommitted} />

        <div className="section-header full-width" style={{ marginTop: 10 }}>
          <h3 className="section-title">Product &amp; Batch Identification</h3>
        </div>

        <Field label="Product Type" name="product_type" value={complaint.product_type} onChange={handleChange('product_type')} options={productTypes} readOnly={isCommitted} />
        <Field label="Product Name" name="product_name" value={complaint.product_name} onChange={handleChange('product_name')} placeholder="Amoxicillin Capsules" readOnly={isCommitted} />
        <Field label="Product Strength / Grade" name="product_strength_grade" value={complaint.product_strength_grade} onChange={handleChange('product_strength_grade')} placeholder="500 mg / IP/BP" readOnly={isCommitted} />
        <Field label="Batch / Lot Number" name="batch_lot_number" value={complaint.batch_lot_number} onChange={handleChange('batch_lot_number')} placeholder="AMX240602" readOnly={isCommitted} />
        <Field label="Affected Quantity" name="affected_quantity" value={complaint.affected_quantity} onChange={handleChange('affected_quantity')} placeholder="12 capsules" readOnly={isCommitted} />
        <Field label="Manufacturing Date" name="manufacturing_date" value={complaint.manufacturing_date} onChange={handleChange('manufacturing_date')} placeholder="March 2026" readOnly={isCommitted} />
        <Field label="Expiry Date" name="expiry_date" value={complaint.expiry_date} onChange={handleChange('expiry_date')} placeholder="February 2028" readOnly={isCommitted} />

        <div className="section-header full-width" style={{ marginTop: 10 }}>
          <h3 className="section-title">Facility &amp; Material Impact</h3>
        </div>

        <Field label="Originating Site / Block" name="originating_site" value={complaint.originating_site} onChange={handleChange('originating_site')} placeholder="Block A / Packaging" readOnly={isCommitted} />
        <Field label="Impacted NPM" name="impacted_npm" value={complaint.impacted_npm} onChange={handleChange('impacted_npm')} placeholder="HDPE bottle / seal liner" readOnly={isCommitted} />

        <div className="section-header full-width" style={{ marginTop: 10 }}>
          <h3 className="section-title">Defect Analysis</h3>
        </div>

        <Field label="Complaint Category" name="complaint_category" value={complaint.complaint_category} onChange={handleChange('complaint_category')} placeholder="Product Defect - Discoloration" readOnly={isCommitted} />
        <Field label="Severity (Suggested)" name="severity" value={complaint.severity} onChange={handleChange('severity')} placeholder="Major" readOnly={isCommitted} />
        <div className="field full-width">
          <label htmlFor="complaint_description">Complaint Description</label>
          <textarea id="complaint_description" value={complaint.complaint_description || ''} onChange={handleChange('complaint_description')} placeholder="Discolored capsules reported..." readOnly={isCommitted} />
        </div>

        <div className="ai-box full-width">
          <div className="ai-header">
            <strong>AI Suggested Fields (Human Review Required)</strong>
            <span className="ai-pill">AI</span>
          </div>
          <div className="form-grid">
            <Field label="Suggested Next Action" name="suggested_next_action" value={complaint.suggested_next_action} onChange={handleChange('suggested_next_action')} placeholder="Route to QA investigation" aiSuggested readOnly={isCommitted} />
            <Field label="Initial Risk Assessment" name="initial_risk_assessment" value={complaint.initial_risk_assessment} onChange={handleChange('initial_risk_assessment')} placeholder="Potential packaging seal failure" aiSuggested readOnly={isCommitted} />
          </div>
        </div>

        <div className="action-buttons full-width" style={{ marginTop: 20 }}>
          <button className="primary-btn" onClick={handleSubmit} disabled={loading || !hasRequiredFields || isCommitted}>
            {loading ? 'Saving...' : complaint.id ? 'Update Complaint' : 'Save Complaint'}
          </button>
          {canReview && (
            <button
              className="secondary-btn"
              onClick={handleAnalyze}
              disabled={aiLoading || !complaint.id || isCommitted || isAiProcessing}
            >
              {aiLoading || isAiProcessing ? 'Analyzing...' : 'Analyze with AI'}
            </button>
          )}
          {canReview && (
            <button
              className="secondary-btn"
              onClick={handleMarkReady}
              disabled={markReadyLoading || !complaint.id || !isAiAnalyzed}
            >
              {markReadyLoading ? 'Marking Ready...' : 'Mark Ready to Commit'}
            </button>
          )}
          {canReview && (
            <button
              className="secondary-btn"
              onClick={handleCommit}
              disabled={commitLoading || !complaint.id || !isReadyToCommit}
              style={{ backgroundColor: '#4CAF50' }}
            >
              {commitLoading ? 'Committing...' : 'Commit to QMS Ledger'}
            </button>
          )}
          <button className="secondary-btn" onClick={handleNew}>
            New Complaint
          </button>
        </div>
      </div>

      {canReview && (
        <AIReviewPanel
          complaintId={complaint.id || null}
          aiAnalysis={aiAnalysis}
          aiLoading={aiLoading}
          aiError={aiError}
          onRetry={handleAnalyze}
          extractionFieldLabels={EXTRACTION_FIELD_LABELS}
        />
      )}

      {complaint.id && (
        <div className="complaint-metadata full-width" style={{ marginTop: 20, fontSize: '0.85em', color: '#666' }}>
          <p>Complaint #: {complaint.complaint_number}</p>
          <p>Created: {complaint.created_at ? new Date(complaint.created_at).toLocaleString() : 'N/A'}</p>
          <p>Updated: {complaint.updated_at ? new Date(complaint.updated_at).toLocaleString() : 'N/A'}</p>
        </div>
      )}
    </div>
  );
}

export default ComplaintForm;
