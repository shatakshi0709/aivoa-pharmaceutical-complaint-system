import { useRef, useState, type ChangeEvent } from 'react';
import { uploadDocument, type DocumentDetail } from '../services/documentApi';

const MAX_CLIENT_SIZE_MB = 10;

interface Props {
  complaintId: number;
  onUploaded: (document: DocumentDetail) => void;
}

function DocumentUpload({ complaintId, onUploaded }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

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
    if (!file) return;

    const validationError = validateClientSide(file);
    if (validationError) {
      setError(validationError);
      if (inputRef.current) inputRef.current.value = '';
      return;
    }

    setUploading(true);
    setError(null);
    try {
      const document = await uploadDocument(complaintId, file);
      onUploaded(document);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed');
    } finally {
      setUploading(false);
      if (inputRef.current) inputRef.current.value = '';
    }
  };

  return (
    <div className="document-upload">
      {error && <div className="error-box">{error}</div>}
      <label className="secondary-btn upload-btn">
        {uploading ? 'Uploading...' : 'Upload PDF Document'}
        <input
          ref={inputRef}
          type="file"
          accept="application/pdf,.pdf"
          onChange={handleChange}
          disabled={uploading}
          hidden
        />
      </label>
    </div>
  );
}

export default DocumentUpload;
