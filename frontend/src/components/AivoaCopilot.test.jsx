import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { Provider } from 'react-redux';
import { configureStore } from '@reduxjs/toolkit';
import complaintReducer, { updateComplaintField } from '../store/complaintSlice';
import AivoaCopilot from './AivoaCopilot';
import * as complaintApi from '../services/complaintApi';

vi.mock('../services/complaintApi');

describe('AivoaCopilot', () => {
  let store;

  beforeEach(() => {
    store = configureStore({ reducer: { complaint: complaintReducer } });
    vi.clearAllMocks();
  });

  const renderCopilot = () =>
    render(
      <Provider store={store}>
        <AivoaCopilot />
      </Provider>,
    );

  it('asks the user to save the complaint first if there is no complaint id', () => {
    window.alert = vi.fn();
    renderCopilot();

    fireEvent.change(screen.getByPlaceholderText(/Change the severity to Major/i), {
      target: { value: 'Change the severity to Major' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    expect(window.alert).toHaveBeenCalledWith(expect.stringMatching(/save the complaint first/i));
    expect(complaintApi.default.sendCopilotMessage).not.toHaveBeenCalled();
  });

  it('sends the message to the backend Copilot endpoint (not local regex matching)', async () => {
    complaintApi.default.sendCopilotMessage.mockResolvedValue({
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
    });
    store.dispatch(updateComplaintField({ field: 'id', value: 7 }));
    renderCopilot();

    const message =
      'The customer is ABC Formulations Ltd., the batch is MFH260712A, and the affected quantity is 25 kg. Please update these details.';
    fireEvent.change(screen.getByPlaceholderText(/Change the severity to Major/i), { target: { value: message } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    await waitFor(() => expect(complaintApi.default.sendCopilotMessage).toHaveBeenCalledWith(7, message));

    expect(await screen.findByText(/Updated customer name; batch lot number; affected quantity\./i)).toBeInTheDocument();

    // Redux was updated, and the field values are now visible via the UI without a page reload
    expect(store.getState().complaint.currentComplaint.customer_name).toBe('ABC Formulations Ltd.');
    expect(store.getState().complaint.currentComplaint.batch_lot_number).toBe('MFH260712A');
    expect(store.getState().complaint.currentComplaint.affected_quantity).toBe('25 kg');
  });

  it('shows a thinking indicator while the request is in flight and disables input', async () => {
    complaintApi.default.sendCopilotMessage.mockImplementation(() => new Promise(() => {}));
    store.dispatch(updateComplaintField({ field: 'id', value: 7 }));
    renderCopilot();

    fireEvent.change(screen.getByPlaceholderText(/Change the severity to Major/i), { target: { value: 'hi' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    expect(await screen.findByText(/Thinking/i)).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/Change the severity to Major/i)).toBeDisabled();
  });

  it('shows an error message in the chat if the request fails', async () => {
    complaintApi.default.sendCopilotMessage.mockRejectedValue(new Error('Copilot unavailable'));
    store.dispatch(updateComplaintField({ field: 'id', value: 7 }));
    renderCopilot();

    fireEvent.change(screen.getByPlaceholderText(/Change the severity to Major/i), { target: { value: 'hi' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));

    expect(await screen.findByText('Copilot unavailable')).toBeInTheDocument();
  });
});
