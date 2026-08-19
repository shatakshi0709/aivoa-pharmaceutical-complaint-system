export const API_BASE_URL: string = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api';

export async function parseErrorMessage(response: Response, fallback: string): Promise<string> {
  const body = await response.json().catch(() => null);
  return (body && body.detail) || fallback;
}
