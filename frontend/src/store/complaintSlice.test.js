import { describe, it, expect, beforeEach, vi } from 'vitest';
import { configureStore } from '@reduxjs/toolkit';
import complaintReducer, {
  createComplaint,
  fetchComplaint,
  updateComplaintRecord,
  analyzeComplaintAction,
  commitComplaintAction,
  sendCopilotMessageAction,
  updateComplaintField,
  resetComplaint,
} from '../store/complaintSlice';
import * as complaintApi from '../services/complaintApi';

vi.mock('../services/complaintApi');

describe('complaintSlice', () => {
  let store;

  beforeEach(() => {
    store = configureStore({
      reducer: {
        complaint: complaintReducer,
      },
    });
  });

  describe('updateComplaintField reducer', () => {
    it('should update a single complaint field', () => {
      store.dispatch(updateComplaintField({ field: 'customer_name', value: 'Test Customer' }));
      const state = store.getState().complaint;

      expect(state.currentComplaint.customer_name).toBe('Test Customer');
    });

    it('should maintain other fields when updating one', () => {
      store.dispatch(updateComplaintField({ field: 'customer_name', value: 'Test' }));
      store.dispatch(updateComplaintField({ field: 'product_name', value: 'Product' }));

      const state = store.getState().complaint;
      expect(state.currentComplaint.customer_name).toBe('Test');
      expect(state.currentComplaint.product_name).toBe('Product');
    });
  });

  describe('createComplaint thunk', () => {
    it('should handle successful complaint creation', async () => {
      const mockComplaint = {
        id: 1,
        complaint_number: 'CMP-0001',
        customer_name: 'Test',
        status: 'PENDING_TRIAGE',
      };
      complaintApi.default.createComplaint.mockResolvedValue(mockComplaint);

      await store.dispatch(createComplaint({ customer_name: 'Test' }));

      const state = store.getState().complaint;
      expect(state.currentComplaint.id).toBe(1);
      expect(state.loading).toBe(false);
      expect(state.error).toBe(null);
    });

    it('should handle complaint creation error', async () => {
      const errorMessage = 'Network error';
      complaintApi.default.createComplaint.mockRejectedValue(new Error(errorMessage));

      await store.dispatch(createComplaint({ customer_name: 'Test' }));

      const state = store.getState().complaint;
      expect(state.error).toBe(errorMessage);
      expect(state.loading).toBe(false);
    });
  });

  describe('analyzeComplaintAction thunk', () => {
    it('should handle successful analysis', async () => {
      const mockAnalysis = {
        complaint_id: 1,
        classification: 'Defect',
        risk_assessment: 'High',
        recommendation: 'Investigate',
        confidence: '0.85',
        status: 'UNDER_REVIEW',
      };
      complaintApi.default.analyzeComplaint.mockResolvedValue(mockAnalysis);

      // First, set a complaint with an ID
      store.dispatch(updateComplaintField({ field: 'id', value: 1 }));

      await store.dispatch(analyzeComplaintAction(1));

      const state = store.getState().complaint;
      expect(state.aiAnalysis).toEqual(mockAnalysis);
      expect(state.aiLoading).toBe(false);
      expect(state.aiError).toBe(null);
    });

    it('should handle analysis error', async () => {
      const errorMessage = 'Analysis failed';
      complaintApi.default.analyzeComplaint.mockRejectedValue(new Error(errorMessage));

      await store.dispatch(analyzeComplaintAction(1));

      const state = store.getState().complaint;
      expect(state.aiError).toBe(errorMessage);
      expect(state.aiLoading).toBe(false);
    });
  });

  describe('commitComplaintAction thunk', () => {
    it('should handle successful commit', async () => {
      const mockCommit = { complaint_id: 1, status: 'committed', db_status: 'COMMITTED' };
      complaintApi.default.commitComplaint.mockResolvedValue(mockCommit);

      store.dispatch(updateComplaintField({ field: 'id', value: 1 }));
      await store.dispatch(commitComplaintAction(1));

      const state = store.getState().complaint;
      expect(state.currentComplaint.status).toBe('COMMITTED');
      expect(state.commitLoading).toBe(false);
      expect(state.commitError).toBe(null);
    });

    it('should handle commit error', async () => {
      const errorMessage = 'Commit failed';
      complaintApi.default.commitComplaint.mockRejectedValue(new Error(errorMessage));

      await store.dispatch(commitComplaintAction(1));

      const state = store.getState().complaint;
      expect(state.commitError).toBe(errorMessage);
      expect(state.commitLoading).toBe(false);
    });
  });

  describe('sendCopilotMessageAction thunk', () => {
    it('updates the current complaint in Redux after a successful field update, without a page reload', async () => {
      const mockResponse = {
        intent: 'UPDATE_MULTIPLE_FIELDS',
        message: 'Updated customer name; batch lot number; affected quantity.',
        updates_applied: {
          customer_name: 'ABC Formulations Ltd.',
          batch_lot_number: 'MFH260712A',
          affected_quantity: '25 kg',
        },
        complaint: {
          id: 7,
          customer_name: 'ABC Formulations Ltd.',
          batch_lot_number: 'MFH260712A',
          affected_quantity: '25 kg',
          status: 'PENDING_TRIAGE',
        },
      };
      complaintApi.default.sendCopilotMessage.mockResolvedValue(mockResponse);
      store.dispatch(updateComplaintField({ field: 'id', value: 7 }));

      await store.dispatch(
        sendCopilotMessageAction({
          complaintId: 7,
          message: 'The customer is ABC Formulations Ltd., the batch is MFH260712A, and the affected quantity is 25 kg.',
        })
      );

      const state = store.getState().complaint;
      expect(state.currentComplaint.customer_name).toBe('ABC Formulations Ltd.');
      expect(state.currentComplaint.batch_lot_number).toBe('MFH260712A');
      expect(state.currentComplaint.affected_quantity).toBe('25 kg');
      expect(state.copilotLoading).toBe(false);
      expect(state.copilotError).toBe(null);
    });

    it('records both the user message and the assistant reply in copilotMessages', async () => {
      complaintApi.default.sendCopilotMessage.mockResolvedValue({
        intent: 'GENERAL_HELP',
        message: 'I can help update fields, explain classification, or review missing data.',
        updates_applied: {},
        complaint: { id: 7, status: 'PENDING_TRIAGE' },
      });

      await store.dispatch(sendCopilotMessageAction({ complaintId: 7, message: 'hello' }));

      const state = store.getState().complaint;
      expect(state.copilotMessages).toEqual([
        { role: 'user', message: 'hello' },
        {
          role: 'bot',
          message: 'I can help update fields, explain classification, or review missing data.',
          intent: 'GENERAL_HELP',
        },
      ]);
    });

    it('handles a Copilot error without touching the current complaint', async () => {
      complaintApi.default.sendCopilotMessage.mockRejectedValue(new Error('Copilot unavailable'));
      store.dispatch(updateComplaintField({ field: 'customer_name', value: 'Untouched' }));

      await store.dispatch(sendCopilotMessageAction({ complaintId: 7, message: 'Change severity to Major' }));

      const state = store.getState().complaint;
      expect(state.copilotError).toBe('Copilot unavailable');
      expect(state.copilotLoading).toBe(false);
      expect(state.currentComplaint.customer_name).toBe('Untouched');
    });
  });

  describe('resetComplaint reducer', () => {
    it('should reset all complaint state to initial values', async () => {
      const mockComplaint = { id: 1, complaint_number: 'CMP-0001', customer_name: 'Test' };
      complaintApi.default.createComplaint.mockResolvedValue(mockComplaint);

      await store.dispatch(createComplaint({ customer_name: 'Test' }));

      let state = store.getState().complaint;
      expect(state.currentComplaint.id).toBe(1);

      store.dispatch(resetComplaint());
      state = store.getState().complaint;

      expect(state.currentComplaint.id).toBe(null);
      expect(state.currentComplaint.customer_name).toBe('');
      expect(state.aiAnalysis).toBe(null);
      expect(state.error).toBe(null);
    });
  });
});
