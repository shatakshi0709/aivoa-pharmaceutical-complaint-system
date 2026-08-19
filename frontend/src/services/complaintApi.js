import { API_BASE_URL } from './apiBase';
import { authHeaders } from './authToken';

class ComplaintApiService {
  async listComplaints() {
    const response = await fetch(`${API_BASE_URL}/complaints`, { headers: authHeaders() });
    if (!response.ok) throw new Error(`Failed to list complaints: ${response.statusText}`);
    return response.json();
  }

  async getComplaint(id) {
    const response = await fetch(`${API_BASE_URL}/complaints/${id}`, { headers: authHeaders() });
    if (!response.ok) throw new Error(`Failed to fetch complaint ${id}: ${response.statusText}`);
    return response.json();
  }

  async createComplaint(payload) {
    const response = await fetch(`${API_BASE_URL}/complaints`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify(payload),
    });
    if (!response.ok) {
      const errorData = await response.json().catch(() => ({}));
      throw new Error(errorData.detail || `Failed to create complaint: ${response.statusText}`);
    }
    return response.json();
  }

  async updateComplaint(id, payload, reviewAction, rejectedField) {
    const params = new URLSearchParams();
    if (reviewAction) params.set('review_action', reviewAction);
    if (rejectedField) params.set('rejected_field', rejectedField);
    const query = params.toString() ? `?${params.toString()}` : '';
    const response = await fetch(`${API_BASE_URL}/complaints/${id}${query}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify(payload),
    });
    if (!response.ok) {
      const errorData = await response.json().catch(() => ({}));
      throw new Error(errorData.detail || `Failed to update complaint: ${response.statusText}`);
    }
    return response.json();
  }

  async getAuditHistory(id) {
    const response = await fetch(`${API_BASE_URL}/complaints/${id}/audit`, { headers: authHeaders() });
    if (!response.ok) throw new Error(`Failed to load audit history: ${response.statusText}`);
    return response.json();
  }

  async getLedgerRecord(id) {
    const response = await fetch(`${API_BASE_URL}/complaints/${id}/ledger`, { headers: authHeaders() });
    if (!response.ok) {
      if (response.status === 404) return null;
      throw new Error(`Failed to load ledger record: ${response.statusText}`);
    }
    return response.json();
  }

  async analyzeComplaint(id) {
    const response = await fetch(`${API_BASE_URL}/complaints/${id}/analyze`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
    });
    if (!response.ok) {
      const errorData = await response.json().catch(() => ({}));
      throw new Error(errorData.detail || `Failed to analyze complaint: ${response.statusText}`);
    }
    return response.json();
  }

  async getRootCauseRecommendation(id) {
    const response = await fetch(`${API_BASE_URL}/complaints/${id}/root-cause-recommendation`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
    });
    if (!response.ok) {
      const errorData = await response.json().catch(() => ({}));
      throw new Error(errorData.detail || `Failed to get root cause recommendation: ${response.statusText}`);
    }
    return response.json();
  }

  async getComplaintSummary(id) {
    const response = await fetch(`${API_BASE_URL}/complaints/${id}/summary`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
    });
    if (!response.ok) {
      const errorData = await response.json().catch(() => ({}));
      throw new Error(errorData.detail || `Failed to get complaint summary: ${response.statusText}`);
    }
    return response.json();
  }

  async markReady(id) {
    const response = await fetch(`${API_BASE_URL}/complaints/${id}/mark-ready`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
    });
    if (!response.ok) {
      const errorData = await response.json().catch(() => ({}));
      throw new Error(errorData.detail || `Failed to mark complaint ready: ${response.statusText}`);
    }
    return response.json();
  }

  async commitComplaint(id) {
    const response = await fetch(`${API_BASE_URL}/complaints/${id}/commit`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
    });
    if (!response.ok) {
      const errorData = await response.json().catch(() => ({}));
      throw new Error(errorData.detail || `Failed to commit complaint: ${response.statusText}`);
    }
    return response.json();
  }

  async sendCopilotMessage(complaintId, message) {
    const response = await fetch(`${API_BASE_URL}/copilot/message`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ complaint_id: complaintId, message }),
    });
    if (!response.ok) {
      const errorData = await response.json().catch(() => ({}));
      throw new Error(errorData.detail || `Copilot request failed: ${response.statusText}`);
    }
    return response.json();
  }

  async deleteComplaint(id) {
    const response = await fetch(`${API_BASE_URL}/complaints/${id}`, {
      method: 'DELETE',
      headers: authHeaders(),
    });
    if (!response.ok && response.status !== 204) {
      const errorData = await response.json().catch(() => ({}));
      throw new Error(errorData.detail || `Failed to delete complaint: ${response.statusText}`);
    }
  }
}

export default new ComplaintApiService();
