import { describe, it, expect, beforeEach, vi } from 'vitest';
import complaintApi from '../services/complaintApi';

global.fetch = vi.fn();

describe('complaintApi', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
  });

  describe('createComplaint', () => {
    it('should send a POST request with the correct payload and no auth header when logged out', async () => {
      const mockComplaint = { id: 1, complaint_number: 'CMP-0001', customer_name: 'Test' };
      global.fetch.mockResolvedValueOnce({
        ok: true,
        json: async () => mockComplaint,
      });

      const payload = { customer_name: 'Test', product_name: 'Product' };
      const result = await complaintApi.createComplaint(payload);

      expect(global.fetch).toHaveBeenCalledWith('http://localhost:8000/api/complaints', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      expect(result).toEqual(mockComplaint);
    });

    it('should attach a Bearer token when logged in', async () => {
      localStorage.setItem('aivoa_token', 'test-token');
      global.fetch.mockResolvedValueOnce({ ok: true, json: async () => ({}) });

      await complaintApi.createComplaint({ customer_name: 'Test' });

      expect(global.fetch).toHaveBeenCalledWith(
        'http://localhost:8000/api/complaints',
        expect.objectContaining({
          headers: { 'Content-Type': 'application/json', Authorization: 'Bearer test-token' },
        }),
      );
    });

    it('should throw an error on failed request', async () => {
      global.fetch.mockResolvedValueOnce({
        ok: false,
        statusText: 'Bad Request',
        json: async () => ({ detail: 'Invalid data' }),
      });

      await expect(complaintApi.createComplaint({})).rejects.toThrow('Invalid data');
    });
  });

  describe('getComplaint', () => {
    it('should fetch a complaint by ID', async () => {
      const mockComplaint = { id: 1, complaint_number: 'CMP-0001' };
      global.fetch.mockResolvedValueOnce({
        ok: true,
        json: async () => mockComplaint,
      });

      const result = await complaintApi.getComplaint(1);

      expect(global.fetch).toHaveBeenCalledWith('http://localhost:8000/api/complaints/1', { headers: {} });
      expect(result).toEqual(mockComplaint);
    });
  });

  describe('analyzeComplaint', () => {
    it('should send a POST request to the analyze endpoint', async () => {
      const mockAnalysis = {
        complaint_id: 1,
        classification: 'Defect',
        risk_assessment: 'High',
        recommendation: 'Investigate',
      };
      global.fetch.mockResolvedValueOnce({
        ok: true,
        json: async () => mockAnalysis,
      });

      const result = await complaintApi.analyzeComplaint(1);

      expect(global.fetch).toHaveBeenCalledWith('http://localhost:8000/api/complaints/1/analyze', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
      });
      expect(result).toEqual(mockAnalysis);
    });
  });

  describe('commitComplaint', () => {
    it('should send a POST request to the commit endpoint', async () => {
      const mockCommit = { complaint_id: 1, status: 'committed' };
      global.fetch.mockResolvedValueOnce({
        ok: true,
        json: async () => mockCommit,
      });

      const result = await complaintApi.commitComplaint(1);

      expect(global.fetch).toHaveBeenCalledWith('http://localhost:8000/api/complaints/1/commit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
      });
      expect(result).toEqual(mockCommit);
    });
  });

  describe('getRootCauseRecommendation', () => {
    it('should send a POST request to the root-cause-recommendation endpoint', async () => {
      const mockRecommendation = {
        complaint_id: 1,
        label: 'AI SUGGESTED — Not a final decision',
        root_cause: 'Packaging seal failure during transit.',
        sufficient_evidence: true,
        rationale: 'Discoloration documented in the complaint.',
        confidence: 0.7,
        model_name: 'fake-model',
        provider: 'fake-provider',
      };
      global.fetch.mockResolvedValueOnce({
        ok: true,
        json: async () => mockRecommendation,
      });

      const result = await complaintApi.getRootCauseRecommendation(1);

      expect(global.fetch).toHaveBeenCalledWith('http://localhost:8000/api/complaints/1/root-cause-recommendation', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
      });
      expect(result).toEqual(mockRecommendation);
    });

    it('should throw an error on failed request', async () => {
      global.fetch.mockResolvedValueOnce({
        ok: false,
        statusText: 'Service Unavailable',
        json: async () => ({ detail: 'Root cause recommendation is temporarily unavailable.' }),
      });

      await expect(complaintApi.getRootCauseRecommendation(1)).rejects.toThrow(
        'Root cause recommendation is temporarily unavailable.',
      );
    });
  });

  describe('getComplaintSummary', () => {
    it('should send a POST request to the summary endpoint', async () => {
      const mockSummary = {
        complaint_id: 1,
        label: 'AI-generated — advisory only',
        summary: 'Apollo Pharmacy reported discolored capsules, batch AMX240602.',
        sufficient_evidence: true,
        model_name: 'fake-model',
        provider: 'fake-provider',
      };
      global.fetch.mockResolvedValueOnce({
        ok: true,
        json: async () => mockSummary,
      });

      const result = await complaintApi.getComplaintSummary(1);

      expect(global.fetch).toHaveBeenCalledWith('http://localhost:8000/api/complaints/1/summary', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
      });
      expect(result).toEqual(mockSummary);
    });

    it('should throw an error on failed request', async () => {
      global.fetch.mockResolvedValueOnce({
        ok: false,
        statusText: 'Service Unavailable',
        json: async () => ({ detail: 'Complaint summary is temporarily unavailable.' }),
      });

      await expect(complaintApi.getComplaintSummary(1)).rejects.toThrow(
        'Complaint summary is temporarily unavailable.',
      );
    });
  });

  describe('deleteComplaint', () => {
    it('should send a DELETE request', async () => {
      global.fetch.mockResolvedValueOnce({ ok: true, status: 204 });

      await complaintApi.deleteComplaint(1);

      expect(global.fetch).toHaveBeenCalledWith('http://localhost:8000/api/complaints/1', {
        method: 'DELETE',
        headers: {},
      });
    });

    it('should throw on a forbidden response', async () => {
      global.fetch.mockResolvedValueOnce({
        ok: false,
        status: 403,
        statusText: 'Forbidden',
        json: async () => ({ detail: 'Only an admin can delete complaints' }),
      });

      await expect(complaintApi.deleteComplaint(1)).rejects.toThrow('Only an admin can delete complaints');
    });
  });
});
