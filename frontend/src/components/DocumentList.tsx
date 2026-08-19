import { useState } from 'react';
import { deleteDocument, downloadDocument, type DocumentRead } from '../services/documentApi';

const STATUS_LABELS: Record<DocumentRead['status'], string> = {
  UPLOADED: 'Uploaded',
  TEXT_EXTRACTED: 'Text extracted',
  EXTRACTION_FAILED: 'Extraction failed',
  PASSWORD_PROTECTED: 'Password protected',
  CORRUPTED: 'Corrupted file',
};

interface Props {
  documents: DocumentRead[];
  loading: boolean;
  error: string | null;
  onDeleted: (documentId: number) => void;
}

function DocumentList({ documents, loading, error, onDeleted }: Props) {
  const [busyId, setBusyId] = useState<number | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const handleDownload = async (doc: DocumentRead) => {
    setBusyId(doc.id);
    setActionError(null);
    try {
      await downloadDocument(doc.id, doc.original_filename);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Download failed');
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async (doc: DocumentRead) => {
    if (!window.confirm(`Delete "${doc.original_filename}"?`)) return;
    setBusyId(doc.id);
    setActionError(null);
    try {
      await deleteDocument(doc.id);
      onDeleted(doc.id);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Delete failed');
    } finally {
      setBusyId(null);
    }
  };

  if (loading) {
    return <p className="empty-state">Loading documents...</p>;
  }

  return (
    <div className="document-list">
      {error && <div className="error-box">{error}</div>}
      {actionError && <div className="error-box">{actionError}</div>}

      {documents.length === 0 ? (
        <p className="empty-state">No documents uploaded yet.</p>
      ) : (
        <ul className="document-items">
          {documents.map((doc) => (
            <li key={doc.id} className="document-item">
              <div>
                <strong>{doc.original_filename}</strong>
                <span className={`badge doc-status-${doc.status.toLowerCase()}`}>
                  {STATUS_LABELS[doc.status]}
                </span>
                {doc.extraction_error && <p className="document-error">{doc.extraction_error}</p>}
              </div>
              <div className="document-actions">
                <button className="link-btn" disabled={busyId === doc.id} onClick={() => handleDownload(doc)}>
                  Download
                </button>
                <button
                  className="link-btn danger"
                  disabled={busyId === doc.id}
                  onClick={() => handleDelete(doc)}
                >
                  Delete
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default DocumentList;
