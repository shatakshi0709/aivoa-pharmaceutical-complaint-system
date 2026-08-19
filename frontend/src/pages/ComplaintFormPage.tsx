import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { useDispatch, useSelector } from 'react-redux';
import ComplaintForm from '../components/ComplaintForm';
import AivoaCopilot from '../components/AivoaCopilot';
import DocumentUpload from '../components/DocumentUpload';
import DocumentList from '../components/DocumentList';
import AuditTimeline from '../components/AuditTimeline';
import PdfFirstIntake from '../components/PdfFirstIntake';
import { fetchComplaint, resetComplaint } from '../store/complaintSlice';
import { listDocuments, type DocumentDetail, type DocumentRead } from '../services/documentApi';

function ComplaintFormPage() {
  const { id } = useParams<{ id: string }>();
  const dispatch = useDispatch();
  // complaintSlice.js is untyped JS, hence the light `any` cast at the boundary.
  const complaintId = useSelector((state: any) => state.complaint.currentComplaint.id);
  const complaintStatus = useSelector((state: any) => state.complaint.currentComplaint.status);

  const [documents, setDocuments] = useState<DocumentRead[]>([]);
  const [docsLoading, setDocsLoading] = useState(false);
  const [docsError, setDocsError] = useState<string | null>(null);

  useEffect(() => {
    if (id) {
      dispatch((fetchComplaint as any)(Number(id)));
    } else {
      dispatch(resetComplaint());
    }
  }, [id, dispatch]);

  const loadDocuments = (targetId: number) => {
    setDocsLoading(true);
    setDocsError(null);
    listDocuments(targetId)
      .then(setDocuments)
      .catch((err: Error) => setDocsError(err.message))
      .finally(() => setDocsLoading(false));
  };

  useEffect(() => {
    if (complaintId) {
      loadDocuments(complaintId);
    } else {
      setDocuments([]);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [complaintId]);

  return (
    <div className="workspace-grid">
      <section className="panel form-panel">
        {!id && <PdfFirstIntake />}
        <ComplaintForm />

        {complaintId && (
          <div className="documents-section">
            <div className="section-header">
              <h3 className="section-title">Supporting Documents</h3>
              <DocumentUpload
                complaintId={complaintId}
                onUploaded={(doc: DocumentDetail) => setDocuments((prev) => [doc, ...prev])}
              />
            </div>
            <DocumentList
              documents={documents}
              loading={docsLoading}
              error={docsError}
              onDeleted={(docId) => setDocuments((prev) => prev.filter((d) => d.id !== docId))}
            />
          </div>
        )}

        <AuditTimeline complaintId={complaintId || null} refreshToken={complaintStatus} />
      </section>

      <aside className="panel copilot-panel">
        <AivoaCopilot />
      </aside>
    </div>
  );
}

export default ComplaintFormPage;
