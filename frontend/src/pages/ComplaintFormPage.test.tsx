import { render, screen } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { Provider } from 'react-redux';
import { configureStore } from '@reduxjs/toolkit';
import { vi } from 'vitest';
import complaintReducer from '../store/complaintSlice';
import ComplaintFormPage from './ComplaintFormPage';
import { AuthProvider } from '../auth/AuthContext';
import * as authApi from '../services/authApi';
import * as complaintApi from '../services/complaintApi';
import * as documentApi from '../services/documentApi';

vi.mock('../services/authApi');
vi.mock('../services/complaintApi');
vi.mock('../services/documentApi');

function renderAt(initialPath: string) {
  vi.mocked(authApi.fetchCurrentUser).mockResolvedValue({
    id: 1,
    email: 'reviewer@test.com',
    full_name: 'Reviewer',
    role: 'QA_REVIEWER' as any,
    is_active: true,
    created_at: '2026-01-01T00:00:00Z',
  });
  vi.mocked(complaintApi.default.getComplaint).mockResolvedValue({
    id: 5,
    complaint_number: 'CMP-0005',
    status: 'PENDING_TRIAGE',
  } as any);
  vi.mocked(complaintApi.default.getAuditHistory).mockResolvedValue({ items: [] });
  vi.mocked(documentApi.listDocuments).mockResolvedValue([]);

  const store = configureStore({ reducer: { complaint: complaintReducer } });
  return render(
    <Provider store={store}>
      <MemoryRouter initialEntries={[initialPath]}>
        <AuthProvider>
          <Routes>
            <Route path="/complaints/new" element={<ComplaintFormPage />} />
            <Route path="/complaints/:id" element={<ComplaintFormPage />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>
    </Provider>,
  );
}

describe('ComplaintFormPage', () => {
  beforeEach(() => vi.clearAllMocks());

  it('shows the "Start from Complaint PDF" entry point on /complaints/new', async () => {
    renderAt('/complaints/new');
    expect(await screen.findByText('Start from Complaint PDF')).toBeInTheDocument();
    expect(screen.getByLabelText('Upload PDF', { selector: 'input' })).toBeInTheDocument();
  });

  it('does not show the PDF-first entry point once a complaint already exists', async () => {
    renderAt('/complaints/5');
    await screen.findByText(/CMP-0005/);
    expect(screen.queryByText('Start from Complaint PDF')).not.toBeInTheDocument();
  });
});
