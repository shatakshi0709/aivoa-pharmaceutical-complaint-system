import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent, waitFor, act } from '@testing-library/react';
import { Provider } from 'react-redux';
import { configureStore } from '@reduxjs/toolkit';
import complaintReducer, { createComplaint, analyzeComplaintAction, commitComplaintAction, updateComplaintField } from '../store/complaintSlice';
import ComplaintForm from './ComplaintForm';
import * as complaintApi from '../services/complaintApi';
import { AuthProvider } from '../auth/AuthContext';
import * as authApi from '../services/authApi';

vi.mock('../services/complaintApi');
vi.mock('../services/authApi');

describe('ComplaintForm', () => {
  let store;

  beforeEach(() => {
    store = configureStore({
      reducer: {
        complaint: complaintReducer,
      },
    });
    vi.clearAllMocks();
    // Tests exercise the reviewer-visible Analyze/Commit controls by default;
    // RBAC-visibility itself is covered separately in AIReviewPanel.test.tsx.
    authApi.fetchCurrentUser.mockResolvedValue({
      id: 1,
      email: 'reviewer@test.com',
      full_name: 'Reviewer',
      role: 'QA_REVIEWER',
      is_active: true,
      created_at: '2026-01-01T00:00:00Z',
    });
  });

  const renderForm = () => {
    return render(
      <Provider store={store}>
        <AuthProvider>
          <ComplaintForm />
        </AuthProvider>
      </Provider>
    );
  };

  describe('form rendering', () => {
    it('should render all form sections', () => {
      renderForm();

      expect(screen.getByText('Complaint Form')).toBeInTheDocument();
      expect(screen.getByText(/Origin & Customer Details/i)).toBeInTheDocument();
      expect(screen.getByText(/Product & Batch Identification/i)).toBeInTheDocument();
      expect(screen.getByText(/Facility & Material Impact/i)).toBeInTheDocument();
      expect(screen.getByText(/Defect Analysis/i)).toBeInTheDocument();
    });

    it('should render all required input fields', () => {
      renderForm();

      expect(screen.getByDisplayValue('Pharmacy')).toBeInTheDocument(); // source default
      expect(screen.getByPlaceholderText('Apollo Pharmacy')).toBeInTheDocument();
      expect(screen.getByPlaceholderText('Amoxicillin Capsules')).toBeInTheDocument();
      expect(screen.getByPlaceholderText('AMX240602')).toBeInTheDocument();
      expect(screen.getByPlaceholderText('12 capsules')).toBeInTheDocument();
    });

    it('should render action buttons for a QA reviewer', async () => {
      renderForm();

      expect(screen.getByRole('button', { name: /Save Complaint/i })).toBeInTheDocument();
      expect(await screen.findByRole('button', { name: /Analyze with AI/i })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /Commit to QMS/i })).toBeInTheDocument();
      expect(screen.getByRole('button', { name: /New Complaint/i })).toBeInTheDocument();
    });

    it('should display complaint status badge', () => {
      renderForm();
      expect(screen.getByText('PENDING_TRIAGE')).toBeInTheDocument();
    });
  });

  describe('form field updates', () => {
    it('should update Redux state when form field changes', () => {
      renderForm();

      const customerNameInput = screen.getByPlaceholderText('Apollo Pharmacy');
      fireEvent.change(customerNameInput, { target: { value: 'New Customer' } });

      const state = store.getState().complaint;
      expect(state.currentComplaint.customer_name).toBe('New Customer');
    });

    it('should update multiple fields independently', () => {
      renderForm();

      fireEvent.change(screen.getByPlaceholderText('Apollo Pharmacy'), {
        target: { value: 'Customer A' },
      });
      fireEvent.change(screen.getByPlaceholderText('Amoxicillin Capsules'), {
        target: { value: 'Product B' },
      });

      const state = store.getState().complaint;
      expect(state.currentComplaint.customer_name).toBe('Customer A');
      expect(state.currentComplaint.product_name).toBe('Product B');
    });
  });

  describe('form submission', () => {
    it('should disable Save button when required fields are empty', () => {
      renderForm();

      const saveButton = screen.getByRole('button', { name: /Save Complaint/i });
      expect(saveButton).toBeDisabled();
    });

    it('should enable Save button when required fields are filled', () => {
      renderForm();

      fireEvent.change(screen.getByPlaceholderText('Apollo Pharmacy'), {
        target: { value: 'Customer' },
      });
      fireEvent.change(screen.getByPlaceholderText('Amoxicillin Capsules'), {
        target: { value: 'Product' },
      });
      fireEvent.change(screen.getByPlaceholderText('AMX240602'), {
        target: { value: 'Batch' },
      });
      fireEvent.change(screen.getByPlaceholderText('12 capsules'), {
        target: { value: 'Quantity' },
      });

      const saveButton = screen.getByRole('button', { name: /Save Complaint/i });
      expect(saveButton).not.toBeDisabled();
    });

    it('should call createComplaint action on form submit', async () => {
      const mockComplaint = {
        id: 1,
        complaint_number: 'CMP-0001',
        customer_name: 'Test',
        product_name: 'Product',
        batch_lot_number: 'Batch',
        affected_quantity: 'Qty',
        status: 'PENDING_TRIAGE',
      };
      complaintApi.default.createComplaint.mockResolvedValue(mockComplaint);

      renderForm();

      // Fill required fields
      fireEvent.change(screen.getByPlaceholderText('Apollo Pharmacy'), {
        target: { value: 'Test' },
      });
      fireEvent.change(screen.getByPlaceholderText('Amoxicillin Capsules'), {
        target: { value: 'Product' },
      });
      fireEvent.change(screen.getByPlaceholderText('AMX240602'), {
        target: { value: 'Batch' },
      });
      fireEvent.change(screen.getByPlaceholderText('12 capsules'), {
        target: { value: 'Qty' },
      });

      const saveButton = screen.getByRole('button', { name: /Save Complaint/i });
      fireEvent.click(saveButton);

      await waitFor(() => {
        expect(complaintApi.default.createComplaint).toHaveBeenCalled();
      });
    });
  });

  describe('loading states', () => {
    it('should show loading indicator on Save button during submission', async () => {
      complaintApi.default.createComplaint.mockImplementation(
        () => new Promise(() => {})
      );

      renderForm();

      // Fill required fields
      fireEvent.change(screen.getByPlaceholderText('Apollo Pharmacy'), {
        target: { value: 'Test' },
      });
      fireEvent.change(screen.getByPlaceholderText('Amoxicillin Capsules'), {
        target: { value: 'Product' },
      });
      fireEvent.change(screen.getByPlaceholderText('AMX240602'), {
        target: { value: 'Batch' },
      });
      fireEvent.change(screen.getByPlaceholderText('12 capsules'), {
        target: { value: 'Qty' },
      });

      const saveButton = screen.getByRole('button', { name: /Save Complaint/i });
      fireEvent.click(saveButton);

      await waitFor(() => {
        expect(screen.getByRole('button', { name: /Saving/i })).toBeInTheDocument();
      });
    });
  });

  describe('error handling', () => {
    it('should display error message on failed submission', async () => {
      const errorMessage = 'Network error occurred';
      complaintApi.default.createComplaint.mockRejectedValue(
        new Error(errorMessage)
      );

      renderForm();

      // Fill required fields
      fireEvent.change(screen.getByPlaceholderText('Apollo Pharmacy'), {
        target: { value: 'Test' },
      });
      fireEvent.change(screen.getByPlaceholderText('Amoxicillin Capsules'), {
        target: { value: 'Product' },
      });
      fireEvent.change(screen.getByPlaceholderText('AMX240602'), {
        target: { value: 'Batch' },
      });
      fireEvent.change(screen.getByPlaceholderText('12 capsules'), {
        target: { value: 'Qty' },
      });

      const saveButton = screen.getByRole('button', { name: /Save Complaint/i });
      fireEvent.click(saveButton);

      await waitFor(() => {
        expect(screen.getByText(errorMessage)).toBeInTheDocument();
      });
    });
  });

  describe('AI analysis display', () => {
    it('should show an empty AI review state when no analysis is available', async () => {
      renderForm();

      expect(await screen.findByText(/No AI analysis yet/i)).toBeInTheDocument();
    });

    it('should display AI review box with suggestions when analysis is available', async () => {
      store.dispatch(analyzeComplaintAction.fulfilled(
        {
          complaint_id: 1,
          classification: 'Defect',
          risk_assessment: 'High',
          recommendation: 'Investigate',
          confidence: '0.85',
        },
        'analyzeComplaintAction',
        1
      ));

      renderForm();

      expect(await screen.findByText('AI Review')).toBeInTheDocument();
      expect(screen.getByDisplayValue('Defect')).toBeInTheDocument();
      expect(screen.getByDisplayValue('High')).toBeInTheDocument();
      expect(screen.getByDisplayValue('Investigate')).toBeInTheDocument();
    });
  });

  describe('commit functionality', () => {
    it('should disable Commit button when no AI analysis is available', async () => {
      renderForm();

      const commitButton = await screen.findByRole('button', { name: /Commit to QMS/i });
      expect(commitButton).toBeDisabled();
    });

    it('should disable Commit button when complaint is already committed', async () => {
      store.dispatch(analyzeComplaintAction.fulfilled(
        {
          complaint_id: 1,
          status: 'COMMITTED',
        },
        'analyzeComplaintAction',
        1
      ));

      renderForm();

      const commitButton = await screen.findByRole('button', { name: /Commit to QMS/i });
      expect(commitButton).toBeDisabled();
    });

    it('renders the exact label "Commit to QMS Ledger"', async () => {
      renderForm();
      expect(await screen.findByRole('button', { name: 'Commit to QMS Ledger' })).toBeInTheDocument();
    });

    it('enables the Commit button only when status is READY_TO_COMMIT', async () => {
      store.dispatch(updateComplaintField({ field: 'id', value: 1 }));
      store.dispatch(updateComplaintField({ field: 'status', value: 'AI_ANALYZED' }));
      renderForm();

      const commitButton = await screen.findByRole('button', { name: 'Commit to QMS Ledger' });
      expect(commitButton).toBeDisabled();

      act(() => {
        store.dispatch(updateComplaintField({ field: 'status', value: 'READY_TO_COMMIT' }));
      });
      expect(commitButton).not.toBeDisabled();
    });
  });

  describe('five-state workflow', () => {
    it.each([
      ['PENDING_TRIAGE', 'status-pending_triage'],
      ['AI_PROCESSING', 'status-ai_processing'],
      ['AI_ANALYZED', 'status-ai_analyzed'],
      ['READY_TO_COMMIT', 'status-ready_to_commit'],
      ['COMMITTED', 'status-committed'],
    ])('renders the %s badge with the correct styling class', async (statusValue, expectedClass) => {
      store.dispatch(updateComplaintField({ field: 'status', value: statusValue }));
      renderForm();

      const badge = await screen.findByText(statusValue);
      expect(badge).toHaveClass('badge');
      expect(badge).toHaveClass(expectedClass);
    });

    it('shows "Mark Ready to Commit" enabled only when status is AI_ANALYZED', async () => {
      store.dispatch(updateComplaintField({ field: 'id', value: 1 }));
      renderForm();

      const markReadyButton = await screen.findByRole('button', { name: /Mark Ready to Commit/i });
      expect(markReadyButton).toBeDisabled();

      act(() => {
        store.dispatch(updateComplaintField({ field: 'status', value: 'AI_ANALYZED' }));
      });
      expect(markReadyButton).not.toBeDisabled();
    });

    it('disables Analyze with AI while status is AI_PROCESSING', async () => {
      store.dispatch(updateComplaintField({ field: 'id', value: 1 }));
      store.dispatch(updateComplaintField({ field: 'status', value: 'AI_PROCESSING' }));
      renderForm();

      const analyzeButton = await screen.findByRole('button', { name: /Analyzing/i });
      expect(analyzeButton).toBeDisabled();
    });
  });

  describe('QMS ledger commit confirmation', () => {
    it('shows the ledger identifier and timestamp after a successful commit', async () => {
      store.dispatch(updateComplaintField({ field: 'id', value: 1 }));
      store.dispatch(updateComplaintField({ field: 'status', value: 'READY_TO_COMMIT' }));

      store.dispatch(
        commitComplaintAction.fulfilled(
          {
            complaint_id: 1,
            status: 'committed',
            db_status: 'COMMITTED',
            ledger_reference: 'QMS-000042',
            committed_at: '2026-01-01T12:00:00Z',
          },
          'commitComplaintAction',
          1,
        ),
      );

      renderForm();

      expect(await screen.findByText(/Committed to QMS Ledger/i)).toBeInTheDocument();
      expect(screen.getByText('QMS-000042')).toBeInTheDocument();
    });

    it('does not show a confirmation box before anything has been committed', async () => {
      renderForm();
      await screen.findByRole('button', { name: /Save Complaint/i });
      expect(screen.queryByText(/Committed to QMS Ledger/i)).not.toBeInTheDocument();
    });
  });

  describe('RBAC visibility', () => {
    it('hides Analyze/Commit controls for a SUBMITTER', async () => {
      authApi.fetchCurrentUser.mockResolvedValue({
        id: 2,
        email: 'submitter@test.com',
        full_name: 'Submitter',
        role: 'SUBMITTER',
        is_active: true,
        created_at: '2026-01-01T00:00:00Z',
      });

      renderForm();

      await screen.findByRole('button', { name: /Save Complaint/i });
      expect(screen.queryByRole('button', { name: /Analyze with AI/i })).not.toBeInTheDocument();
      expect(screen.queryByRole('button', { name: /Commit to QMS/i })).not.toBeInTheDocument();
      expect(screen.queryByText('AI Review')).not.toBeInTheDocument();
    });
  });
});
