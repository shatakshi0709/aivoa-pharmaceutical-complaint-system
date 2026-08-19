import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { Provider } from 'react-redux';
import { configureStore } from '@reduxjs/toolkit';
import { vi } from 'vitest';
import complaintReducer from '../store/complaintSlice';
import AIReviewPanel, { type AIAnalysis } from './AIReviewPanel';
import { AuthProvider } from '../auth/AuthContext';
import * as authApi from '../services/authApi';
import * as complaintApi from '../services/complaintApi';

vi.mock('../services/authApi');
vi.mock('../services/complaintApi');

const BASE_ANALYSIS: AIAnalysis = {
  complaint_id: 1,
  analysis_id: 1,
  label: 'AI SUGGESTION',
  classification: 'Product Defect - Discoloration',
  severity: 'Major',
  risk_assessment: 'Potential packaging seal failure.',
  risk_level: 'High',
  recommendation: 'QA review required',
  confidence: '0.8',
  evidence_summary: 'Discoloration explicitly mentioned.',
  model_name: 'gemma2-9b-it',
  provider: 'groq',
  analysis_version: 'v1',
  extracted_fields: { customer_name: 'Apollo Pharmacy', manufacturing_date: null },
  uncertain_fields: ['customer_name'],
  status: 'UNDER_REVIEW',
  validation_errors: [],
  messages: [],
  created_at: '2026-01-01T00:00:00Z',
};

function renderPanel(props: Partial<React.ComponentProps<typeof AIReviewPanel>>, role: string = 'QA_REVIEWER') {
  vi.mocked(authApi.fetchCurrentUser).mockResolvedValue({
    id: 1,
    email: 'reviewer@test.com',
    full_name: 'Reviewer',
    role: role as any,
    is_active: true,
    created_at: '2026-01-01T00:00:00Z',
  });

  const store = configureStore({ reducer: { complaint: complaintReducer } });
  return render(
    <Provider store={store}>
      <AuthProvider>
        <AIReviewPanel
          complaintId={1}
          aiAnalysis={null}
          aiLoading={false}
          aiError={null}
          onRetry={vi.fn()}
          extractionFieldLabels={{ customer_name: 'Customer Name', manufacturing_date: 'Manufacturing Date' }}
          {...props}
        />
      </AuthProvider>
    </Provider>,
  );
}

describe('AIReviewPanel', () => {
  beforeEach(() => vi.clearAllMocks());

  it('shows an empty state when there is no analysis yet', async () => {
    renderPanel({});
    expect(await screen.findByText(/No AI analysis yet/i)).toBeInTheDocument();
  });

  it('shows a loading state while analysis is running', async () => {
    renderPanel({ aiLoading: true });
    expect(await screen.findByText(/Running AI analysis/i)).toBeInTheDocument();
  });

  it('shows an error state with a retry action', async () => {
    const onRetry = vi.fn();
    renderPanel({ aiError: 'AI provider timed out', onRetry });

    expect(await screen.findByText(/AI provider timed out/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Retry Analysis/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it('renders the AI suggestion clearly labeled and never as a final decision', async () => {
    renderPanel({ aiAnalysis: BASE_ANALYSIS });

    expect(await screen.findByText(/AI SUGGESTED/i)).toBeInTheDocument();
    expect(screen.getByText(/does not constitute a final regulatory decision/i)).toBeInTheDocument();
    expect(screen.getByDisplayValue('Product Defect - Discoloration')).toBeInTheDocument();
    expect(screen.getByText('Apollo Pharmacy', { exact: false })).toBeInTheDocument();
    expect(screen.getByText('uncertain')).toBeInTheDocument();
  });

  it('lets a QA reviewer accept a suggestion, applying it via the existing PATCH endpoint', async () => {
    vi.mocked(complaintApi.default.updateComplaint).mockResolvedValue({ id: 1, complaint_category: 'Product Defect - Discoloration' });
    renderPanel({ aiAnalysis: BASE_ANALYSIS });

    await screen.findByDisplayValue('Product Defect - Discoloration');
    const acceptButtons = screen.getAllByRole('button', { name: 'Accept' });
    fireEvent.click(acceptButtons[0]);

    await waitFor(() =>
      expect(complaintApi.default.updateComplaint).toHaveBeenCalledWith(
        1,
        { complaint_category: 'Product Defect - Discoloration' },
        'accept',
        undefined,
      ),
    );
  });

  it('lets a QA reviewer modify a suggestion before applying it', async () => {
    vi.mocked(complaintApi.default.updateComplaint).mockResolvedValue({ id: 1 });
    renderPanel({ aiAnalysis: BASE_ANALYSIS });

    const input = await screen.findByDisplayValue('Product Defect - Discoloration');
    fireEvent.change(input, { target: { value: 'Product Defect - Discoloration (confirmed)' } });

    fireEvent.click(screen.getByRole('button', { name: 'Apply Modified' }));

    await waitFor(() =>
      expect(complaintApi.default.updateComplaint).toHaveBeenCalledWith(
        1,
        { complaint_category: 'Product Defect - Discoloration (confirmed)' },
        'modify',
        undefined,
      ),
    );
  });

  it('lets a QA reviewer reject a suggestion, dismissing it instantly while logging a HUMAN_REVIEW audit event', async () => {
    vi.mocked(complaintApi.default.updateComplaint).mockResolvedValue({ id: 1 });
    renderPanel({ aiAnalysis: BASE_ANALYSIS });

    await screen.findByDisplayValue('Product Defect - Discoloration');
    const rejectButtons = screen.getAllByRole('button', { name: 'Reject' });
    fireEvent.click(rejectButtons[0]);

    // Dismissal is instant — no waiting on the network call
    expect(screen.queryByDisplayValue('Product Defect - Discoloration')).not.toBeInTheDocument();

    // No complaint field is ever sent — only the reject signal + which field it was
    await waitFor(() =>
      expect(complaintApi.default.updateComplaint).toHaveBeenCalledWith(1, {}, 'reject', 'complaint_category'),
    );
  });

  it('rejecting an AI-extracted field also logs a HUMAN_REVIEW event for that field', async () => {
    vi.mocked(complaintApi.default.updateComplaint).mockResolvedValue({ id: 1 });
    renderPanel({ aiAnalysis: BASE_ANALYSIS });

    await screen.findByText('Apollo Pharmacy', { exact: false });
    const rejectButtons = screen.getAllByRole('button', { name: 'Reject' });
    fireEvent.click(rejectButtons[rejectButtons.length - 1]); // last reject = the extracted-field row

    expect(screen.queryByText('Apollo Pharmacy', { exact: false })).not.toBeInTheDocument();
    await waitFor(() =>
      expect(complaintApi.default.updateComplaint).toHaveBeenCalledWith(1, {}, 'reject', 'customer_name'),
    );
  });

  it('shows read-only suggestions (no accept/modify/reject) for a SUBMITTER', async () => {
    renderPanel({ aiAnalysis: BASE_ANALYSIS }, 'SUBMITTER');

    expect(await screen.findByText('Product Defect - Discoloration')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Accept' })).not.toBeInTheDocument();
    expect(screen.queryByDisplayValue('Product Defect - Discoloration')).not.toBeInTheDocument();
  });

  it('surfaces degraded-stage validation errors without hiding the rest of the result', async () => {
    renderPanel({
      aiAnalysis: { ...BASE_ANALYSIS, validation_errors: ['risk: model returned malformed output (ValidationError)'] },
    });

    expect(await screen.findByText(/risk: model returned malformed output/i)).toBeInTheDocument();
    expect(screen.getByDisplayValue('Product Defect - Discoloration')).toBeInTheDocument();
  });
});
