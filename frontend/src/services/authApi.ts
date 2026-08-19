import { API_BASE_URL, parseErrorMessage } from './apiBase';
import { authHeaders, clearToken, setToken } from './authToken';

export type UserRole = 'SUBMITTER' | 'QA_REVIEWER' | 'ADMIN';

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export async function register(email: string, password: string, fullName: string): Promise<AuthResponse> {
  const response = await fetch(`${API_BASE_URL}/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password, full_name: fullName }),
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response, 'Registration failed'));
  }
  const data: AuthResponse = await response.json();
  setToken(data.access_token);
  return data;
}

export async function login(email: string, password: string): Promise<AuthResponse> {
  const response = await fetch(`${API_BASE_URL}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });
  if (!response.ok) {
    throw new Error(await parseErrorMessage(response, 'Incorrect email or password'));
  }
  const data: AuthResponse = await response.json();
  setToken(data.access_token);
  return data;
}

export function logout(): void {
  clearToken();
}

export async function fetchCurrentUser(): Promise<User | null> {
  const headers = authHeaders();
  if (!headers.Authorization) return null;

  const response = await fetch(`${API_BASE_URL}/auth/me`, { headers });
  if (!response.ok) {
    clearToken();
    return null;
  }
  return response.json();
}
