import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { Provider } from 'react-redux';
import { configureStore } from '@reduxjs/toolkit';
import { vi } from 'vitest';
import complaintReducer from '../store/complaintSlice';
import PdfFirstIntake from './PdfFirstIntake';
import { AuthProvider } from '../auth/AuthContext';
import * as authApi from '../services/authApi';
import * as complaintApi from '../services/complaintApi';
import * as documentApi from '../services/documentApi';
import type { DocumentDetail } from '../services/documentApi';

vi.mock('../services/authApi');
vi.mock('../services/complaintApi');
vi.mock('../services/documentApi');

const mockNavigate = vi.fn();
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return { ...actual, useNavigate: () => mockNavigate };
});

const DRAFT_COMPLAINT = {
  id: 42,
  complaint_number: 'CMP-0042',
  source: 'Other',
  customer_name: 'Pending PDF extraction',
  product_type: 'FDF',
  product_name: 'Pending PDF extraction',
  product_strength_grade: 'Pending PDF extraction',
  batch_lot_number: 'Pending PDF extraction',
  affected_quantity: 'Pending PDF extraction',
  status: 'PENDING_TRIAGE',
};

const MOCK_DOCUMENT: DocumentDetail = {
  id: 1,
  complaint_id: 42,
  uploaded_by_user_id: 1,
  original_filename: 'complaint.pdf',
  content_type: 'application/pdf',
  file_size: 100,
  status: 'TEXT_EXTRACTED',
  extraction_error: null,
  created_at: '2026-01-01T00:00:00Z',
  extracted_text: 'Discolored capsules from Apollo Pharmacy, batch AMX240602.',
};

async function renderComponent(role: string = 'QA_REVIEWER') {
  vi.mocked(authApi.fetchCurrentUser).mockResolvedValue({
    id: 1,
    email: 'user@test.com',
    full_name: 'Test User',
    role: role as any,
    is_active: true,
    created_at: '2026-01-01T00:00:00Z',
  });

  const store = configureStore({ reducer: { complaint: complaintReducer } });
  const utils = render(
    <Provider store={store}>
      <AuthProvider>
        <PdfFirstIntake />
      </AuthProvider>
    </Provider>,
  );

  // Wait for the auth effect to resolve so canAnalyze reflects the mocked
  // role before a test fires a file selection — the hint text differs by
  // role, so it's a reliable signal that the user is settled.
  const canAnalyze = role === 'QA_REVIEWER' || role === 'ADMIN';
  await screen.findByText(canAnalyze ? /review the/i : /a QA reviewer will/i);
  return utils;
}

function selectPdf() {
  const input = screen.getByLabelText(/Upload PDF/i, { selector: 'input' });
  const file = new File(['%PDF-1.4 ...'], 'complaint.pdf', { type: 'application/pdf' });
  fireEvent.change(input, { target: { files: [file] } });
}

describe('PdfFirstIntake', () => {
  beforeEach(() => vi.clearAllMocks());

  it('renders the "Start from Complaint PDF" entry point', async () => {
    await renderComponent();
    expect(screen.getByText('Start from Complaint PDF')).toBeInTheDocument();
    expect(screen.getByLabelText('Upload PDF', { selector: 'input' })).toBeInTheDocument();
  });

  it('selecting a PDF calls the existing complaint creation API with placeholder values', async () => {
    vi.mocked(complaintApi.default.createComplaint).mockResolvedValue(DRAFT_COMPLAINT);
    vi.mocked(documentApi.uploadDocument).mockResolvedValue(MOCK_DOCUMENT);
    vi.mocked(complaintApi.default.analyzeComplaint).mockResolvedValue({ complaint_id: 42, status: 'AI_ANALYZED' });

    await renderComponent();
    selectPdf();

    await waitFor(() =>
      expect(complaintApi.default.createComplaint).toHaveBeenCalledWith(
        expect.objectContaining({
          customer_name: 'Pending PDF extraction',
          product_name: 'Pending PDF extraction',
          batch_lot_number: 'Pending PDF extraction',
        }),
      ),
    );
  });

  it('calls the upload API with the newly created complaint id', async () => {
    vi.mocked(complaintApi.default.createComplaint).mockResolvedValue(DRAFT_COMPLAINT);
    vi.mocked(documentApi.uploadDocument).mockResolvedValue(MOCK_DOCUMENT);
    vi.mocked(complaintApi.default.analyzeComplaint).mockResolvedValue({ complaint_id: 42, status: 'AI_ANALYZED' });

    await renderComponent();
    selectPdf();

    await waitFor(() => expect(documentApi.uploadDocument).toHaveBeenCalledWith(42, expect.any(File)));
  });

  it('calls the analyze API (LangGraph workflow) after a successful upload, for a QA reviewer', async () => {
    vi.mocked(complaintApi.default.createComplaint).mockResolvedValue(DRAFT_COMPLAINT);
    vi.mocked(documentApi.uploadDocument).mockResolvedValue(MOCK_DOCUMENT);
    vi.mocked(complaintApi.default.analyzeComplaint).mockResolvedValue({ complaint_id: 42, status: 'AI_ANALYZED' });

    await renderComponent('QA_REVIEWER');
    selectPdf();

    await waitFor(() => expect(complaintApi.default.analyzeComplaint).toHaveBeenCalledWith(42));
  });

  it('navigates to /complaints/{id} after a successful create -> upload -> analyze sequence', async () => {
    vi.mocked(complaintApi.default.createComplaint).mockResolvedValue(DRAFT_COMPLAINT);
    vi.mocked(documentApi.uploadDocument).mockResolvedValue(MOCK_DOCUMENT);
    vi.mocked(complaintApi.default.analyzeComplaint).mockResolvedValue({ complaint_id: 42, status: 'AI_ANALYZED' });

    await renderComponent();
    selectPdf();

    await waitFor(() => expect(mockNavigate).toHaveBeenCalledWith('/complaints/42'));
  });

  it('shows progress states while processing and prevents duplicate uploads', async () => {
    vi.mocked(complaintApi.default.createComplaint).mockResolvedValue(DRAFT_COMPLAINT);
    let resolveUpload: (value: DocumentDetail) => void = () => {};
    vi.mocked(documentApi.uploadDocument).mockReturnValue(
      new Promise((resolve) => {
        resolveUpload = resolve;
      }),
    );

    await renderComponent();
    selectPdf();

    expect(await screen.findByText('Uploading document...')).toBeInTheDocument();
    // The control is disabled while processing — a second file selection cannot start a duplicate run
    expect(screen.getByLabelText(/Uploading document/i, { selector: 'input' })).toBeDisabled();
    expect(complaintApi.default.createComplaint).toHaveBeenCalledTimes(1);

    resolveUpload(MOCK_DOCUMENT);
    await waitFor(() => expect(mockNavigate).toHaveBeenCalled());
  });

  it('shows an error and does not navigate if the upload fails', async () => {
    vi.mocked(complaintApi.default.createComplaint).mockResolvedValue(DRAFT_COMPLAINT);
    vi.mocked(documentApi.uploadDocument).mockRejectedValue(new Error('Upload failed'));

    await renderComponent();
    selectPdf();

    expect(await screen.findByText(/Upload failed/i)).toBeInTheDocument();
    expect(screen.getByText(/draft complaint \(#42\)/i)).toBeInTheDocument();
    expect(complaintApi.default.analyzeComplaint).not.toHaveBeenCalled();
    expect(mockNavigate).not.toHaveBeenCalled();
    // Control resets so the user can retry
    expect(screen.getByLabelText('Upload PDF', { selector: 'input' })).toBeInTheDocument();
  });

  it('shows an error and does not navigate if analysis fails', async () => {
    vi.mocked(complaintApi.default.createComplaint).mockResolvedValue(DRAFT_COMPLAINT);
    vi.mocked(documentApi.uploadDocument).mockResolvedValue(MOCK_DOCUMENT);
    vi.mocked(complaintApi.default.analyzeComplaint).mockRejectedValue(
      new Error('AI analysis is temporarily unavailable.'),
    );

    await renderComponent('QA_REVIEWER');
    selectPdf();

    expect(await screen.findByText(/AI analysis is temporarily unavailable/i)).toBeInTheDocument();
    expect(mockNavigate).not.toHaveBeenCalled();
  });

  it('rejects a non-PDF file before calling any API', async () => {
    await renderComponent();
    const input = screen.getByLabelText(/Upload PDF/i, { selector: 'input' });
    const file = new File(['hello'], 'notes.txt', { type: 'text/plain' });
    fireEvent.change(input, { target: { files: [file] } });

    expect(await screen.findByText('Only PDF files are accepted')).toBeInTheDocument();
    expect(complaintApi.default.createComplaint).not.toHaveBeenCalled();
  });

  describe('SUBMITTER role (cannot call /analyze)', () => {
    it('creates the draft and uploads the PDF, but never calls the analyze API', async () => {
      vi.mocked(complaintApi.default.createComplaint).mockResolvedValue(DRAFT_COMPLAINT);
      vi.mocked(documentApi.uploadDocument).mockResolvedValue(MOCK_DOCUMENT);

      await renderComponent('SUBMITTER');
      selectPdf();

      await waitFor(() => expect(documentApi.uploadDocument).toHaveBeenCalledWith(42, expect.any(File)));
      expect(complaintApi.default.analyzeComplaint).not.toHaveBeenCalled();
    });

    it('still navigates to /complaints/{id} after create -> upload, skipping analyze', async () => {
      vi.mocked(complaintApi.default.createComplaint).mockResolvedValue(DRAFT_COMPLAINT);
      vi.mocked(documentApi.uploadDocument).mockResolvedValue(MOCK_DOCUMENT);

      await renderComponent('SUBMITTER');
      selectPdf();

      await waitFor(() => expect(mockNavigate).toHaveBeenCalledWith('/complaints/42'));
      expect(complaintApi.default.analyzeComplaint).not.toHaveBeenCalled();
    });

    it('never shows a permission error, because /analyze is never attempted', async () => {
      vi.mocked(complaintApi.default.createComplaint).mockResolvedValue(DRAFT_COMPLAINT);
      vi.mocked(documentApi.uploadDocument).mockResolvedValue(MOCK_DOCUMENT);

      await renderComponent('SUBMITTER');
      selectPdf();

      await waitFor(() => expect(mockNavigate).toHaveBeenCalled());
      expect(screen.queryByText(/do not have permission/i)).not.toBeInTheDocument();
    });
  });
});
