import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { vi } from 'vitest';
import DocumentUpload from './DocumentUpload';
import * as documentApi from '../services/documentApi';
import type { DocumentDetail } from '../services/documentApi';

vi.mock('../services/documentApi');

describe('DocumentUpload', () => {
  beforeEach(() => vi.clearAllMocks());

  it('rejects a non-PDF file before calling the API', async () => {
    const onUploaded = vi.fn();
    render(<DocumentUpload complaintId={1} onUploaded={onUploaded} />);

    const input = screen.getByLabelText(/Upload PDF Document/i, { selector: 'input' });
    const file = new File(['hello'], 'notes.txt', { type: 'text/plain' });
    fireEvent.change(input, { target: { files: [file] } });

    expect(await screen.findByText('Only PDF files are accepted')).toBeInTheDocument();
    expect(documentApi.uploadDocument).not.toHaveBeenCalled();
  });

  it('uploads a valid PDF and reports the result', async () => {
    const mockDoc: DocumentDetail = {
      id: 1,
      complaint_id: 1,
      uploaded_by_user_id: 1,
      original_filename: 'sample.pdf',
      content_type: 'application/pdf',
      file_size: 100,
      status: 'TEXT_EXTRACTED',
      extraction_error: null,
      created_at: '2026-01-01T00:00:00Z',
      extracted_text: 'hello world',
    };
    vi.mocked(documentApi.uploadDocument).mockResolvedValue(mockDoc);
    const onUploaded = vi.fn();
    render(<DocumentUpload complaintId={1} onUploaded={onUploaded} />);

    const input = screen.getByLabelText(/Upload PDF Document/i, { selector: 'input' });
    const file = new File(['%PDF-1.4 ...'], 'sample.pdf', { type: 'application/pdf' });
    fireEvent.change(input, { target: { files: [file] } });

    await waitFor(() => expect(onUploaded).toHaveBeenCalledWith(mockDoc));
  });
});
