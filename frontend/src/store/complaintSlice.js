import { createAsyncThunk, createSlice } from '@reduxjs/toolkit';
import complaintApi from '../services/complaintApi';

const initialComplaint = {
  id: null,
  complaint_number: '',
  source: 'Pharmacy',
  customer_name: '',
  product_type: 'FDF',
  product_name: '',
  product_strength_grade: '',
  batch_lot_number: '',
  affected_quantity: '',
  manufacturing_date: '',
  expiry_date: '',
  originating_site: '',
  impacted_npm: '',
  complaint_category: '',
  complaint_description: '',
  severity: '',
  suggested_next_action: '',
  initial_risk_assessment: '',
  status: 'PENDING_TRIAGE',
  created_at: null,
  updated_at: null,
};

export const createComplaint = createAsyncThunk(
  'complaint/createComplaint',
  async (payload, { rejectWithValue }) => {
    try {
      const response = await complaintApi.createComplaint(payload);
      return response;
    } catch (error) {
      return rejectWithValue(error.message);
    }
  }
);

export const fetchComplaint = createAsyncThunk(
  'complaint/fetchComplaint',
  async (id, { rejectWithValue }) => {
    try {
      const response = await complaintApi.getComplaint(id);
      return response;
    } catch (error) {
      return rejectWithValue(error.message);
    }
  }
);

export const updateComplaintRecord = createAsyncThunk(
  'complaint/updateComplaintRecord',
  async ({ id, payload, reviewAction, rejectedField }, { rejectWithValue }) => {
    try {
      const response = await complaintApi.updateComplaint(id, payload, reviewAction, rejectedField);
      return response;
    } catch (error) {
      return rejectWithValue(error.message);
    }
  }
);

export const analyzeComplaintAction = createAsyncThunk(
  'complaint/analyzeComplaint',
  async (id, { rejectWithValue }) => {
    try {
      const response = await complaintApi.analyzeComplaint(id);
      return response;
    } catch (error) {
      return rejectWithValue(error.message);
    }
  }
);

export const markReadyAction = createAsyncThunk(
  'complaint/markReady',
  async (id, { rejectWithValue }) => {
    try {
      const response = await complaintApi.markReady(id);
      return response;
    } catch (error) {
      return rejectWithValue(error.message);
    }
  }
);

export const commitComplaintAction = createAsyncThunk(
  'complaint/commitComplaint',
  async (id, { rejectWithValue }) => {
    try {
      const response = await complaintApi.commitComplaint(id);
      return response;
    } catch (error) {
      return rejectWithValue(error.message);
    }
  }
);

export const sendCopilotMessageAction = createAsyncThunk(
  'complaint/sendCopilotMessage',
  async ({ complaintId, message }, { rejectWithValue }) => {
    try {
      const response = await complaintApi.sendCopilotMessage(complaintId, message);
      return { userMessage: message, ...response };
    } catch (error) {
      return rejectWithValue({ userMessage: message, error: error.message });
    }
  }
);

const complaintSlice = createSlice({
  name: 'complaint',
  initialState: {
    currentComplaint: initialComplaint,
    complaints: [],
    loading: false,
    error: null,
    status: 'idle',
    aiAnalysis: null,
    aiLoading: false,
    aiError: null,
    copilotMessages: [],
    copilotLoading: false,
    copilotError: null,
    uploadState: 'idle',
    markReadyLoading: false,
    markReadyError: null,
    commitLoading: false,
    commitError: null,
    commitConfirmation: null,
  },
  reducers: {
    setComplaint: (state, action) => {
      state.currentComplaint = { ...initialComplaint, ...action.payload };
    },
    updateComplaintField: (state, action) => {
      const { field, value } = action.payload;
      state.currentComplaint[field] = value;
    },
    updateMultipleFields: (state, action) => {
      state.currentComplaint = { ...state.currentComplaint, ...action.payload };
    },
    setAIAnalysis: (state, action) => {
      state.aiAnalysis = action.payload;
    },
    addCopilotMessage: (state, action) => {
      state.copilotMessages.push(action.payload);
    },
    setStatus: (state, action) => {
      state.status = action.payload;
      if (state.currentComplaint) {
        state.currentComplaint.status = action.payload;
      }
    },
    resetComplaint: (state) => {
      state.currentComplaint = initialComplaint;
      state.aiAnalysis = null;
      state.error = null;
      state.aiError = null;
      state.status = 'idle';
      state.aiLoading = false;
      state.markReadyLoading = false;
      state.markReadyError = null;
      state.commitLoading = false;
      state.commitError = null;
      state.commitConfirmation = null;
    },
    clearAIAnalysis: (state) => {
      state.aiAnalysis = null;
      state.aiError = null;
      state.aiLoading = false;
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(createComplaint.pending, (state) => {
        state.loading = true;
        state.error = null;
        state.status = 'loading';
      })
      .addCase(createComplaint.fulfilled, (state, action) => {
        state.loading = false;
        state.status = 'idle';
        state.currentComplaint = action.payload;
      })
      .addCase(createComplaint.rejected, (state, action) => {
        state.loading = false;
        state.error = action.payload;
        state.status = 'error';
      })
      .addCase(fetchComplaint.pending, (state) => {
        state.loading = true;
        state.error = null;
        state.status = 'loading';
      })
      .addCase(fetchComplaint.fulfilled, (state, action) => {
        state.loading = false;
        state.status = 'idle';
        state.currentComplaint = action.payload;
      })
      .addCase(fetchComplaint.rejected, (state, action) => {
        state.loading = false;
        state.error = action.payload;
        state.status = 'error';
      })
      .addCase(updateComplaintRecord.pending, (state) => {
        state.loading = true;
        state.error = null;
      })
      .addCase(updateComplaintRecord.fulfilled, (state, action) => {
        state.loading = false;
        state.currentComplaint = action.payload;
      })
      .addCase(updateComplaintRecord.rejected, (state, action) => {
        state.loading = false;
        state.error = action.payload;
      })
      .addCase(analyzeComplaintAction.pending, (state) => {
        state.aiLoading = true;
        state.aiError = null;
      })
      .addCase(analyzeComplaintAction.fulfilled, (state, action) => {
        state.aiLoading = false;
        state.aiAnalysis = action.payload;
        state.currentComplaint.status = action.payload.status;
      })
      .addCase(analyzeComplaintAction.rejected, (state, action) => {
        state.aiLoading = false;
        state.aiError = action.payload;
      })
      .addCase(markReadyAction.pending, (state) => {
        state.markReadyLoading = true;
        state.markReadyError = null;
      })
      .addCase(markReadyAction.fulfilled, (state, action) => {
        state.markReadyLoading = false;
        state.currentComplaint = action.payload;
      })
      .addCase(markReadyAction.rejected, (state, action) => {
        state.markReadyLoading = false;
        state.markReadyError = action.payload;
      })
      .addCase(commitComplaintAction.pending, (state) => {
        state.commitLoading = true;
        state.commitError = null;
        state.commitConfirmation = null;
      })
      .addCase(commitComplaintAction.fulfilled, (state, action) => {
        state.commitLoading = false;
        state.currentComplaint.status = action.payload.db_status || 'COMMITTED';
        state.commitConfirmation = {
          ledgerReference: action.payload.ledger_reference,
          committedAt: action.payload.committed_at,
        };
      })
      .addCase(commitComplaintAction.rejected, (state, action) => {
        state.commitLoading = false;
        state.commitError = action.payload;
      })
      .addCase(sendCopilotMessageAction.pending, (state, action) => {
        state.copilotLoading = true;
        state.copilotError = null;
        state.copilotMessages.push({ role: 'user', message: action.meta.arg.message });
      })
      .addCase(sendCopilotMessageAction.fulfilled, (state, action) => {
        state.copilotLoading = false;
        state.copilotMessages.push({ role: 'bot', message: action.payload.message, intent: action.payload.intent });
        if (action.payload.complaint) {
          state.currentComplaint = action.payload.complaint;
        }
      })
      .addCase(sendCopilotMessageAction.rejected, (state, action) => {
        state.copilotLoading = false;
        const errorMessage = action.payload?.error || 'The Copilot could not process that request.';
        state.copilotError = errorMessage;
        state.copilotMessages.push({ role: 'bot', message: errorMessage });
      });
  },
});

export const {
  setComplaint,
  updateComplaintField,
  updateMultipleFields,
  setAIAnalysis,
  addCopilotMessage,
  setStatus,
  resetComplaint,
  clearAIAnalysis,
} = complaintSlice.actions;

export default complaintSlice.reducer;
