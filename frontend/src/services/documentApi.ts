import { API_BASE_URL, parseErrorMessage } from './apiBase';
import { authHeaders } from './authToken';

export type DocumentStatus =
  | 'UPLOADED'
  | 'TEXT_EXTRACTED'
  | 'EXTRACTION_FAILED'
  | 'PASSWORD_PROTECTED'
  | 'CORRUPTED';

export interface DocumentRead {
  id: number;
  complaint_id: number;
  uploaded_by_user_id: number;
  original_filename: string;
  content_type: string;
  file_size: number;
  status: DocumentStatus;
  extraction_error: string | null;
  created_at: string;
}

export interface DocumentDetail extends DocumentRead {
  extracted_text: string | null;
}

export async function listDocuments(complaintId: number): Promise<DocumentRead[]> {
  const response = await fetch(`${API_BASE_URL}/uploads/complaint/${complaintId}`, {
    headers: authHeaders(),
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response, 'Failed to load documents'));
  }
  const body = await response.json();
  return body.items;
}

export async function uploadDocument(complaintId: number, file: File): Promise<DocumentDetail> {
  const formData = new FormData();
  formData.append('file', file);

  const response = await fetch(`${API_BASE_URL}/uploads/complaint/${complaintId}`, {
    method: 'POST',
    // Do not set Content-Type manually — the browser must generate the
    // multipart boundary itself.
    headers: authHeaders(),
    body: formData,
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response, 'Upload failed'));
  }
  return response.json();
}

export async function deleteDocument(documentId: number): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/uploads/${documentId}`, {
    method: 'DELETE',
    headers: authHeaders(),
  });
  if (!response.ok && response.status !== 204) {
    throw new Error(await parseErrorMessage(response, 'Failed to delete document'));
  }
}

export async function downloadDocument(documentId: number, filename: string): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/uploads/${documentId}/download`, {
    headers: authHeaders(),
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response, 'Failed to download document'));
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
