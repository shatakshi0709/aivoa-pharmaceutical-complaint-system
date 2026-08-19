import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { vi } from 'vitest';
import LoginPage from './LoginPage';
import { AuthProvider } from '../auth/AuthContext';
import * as authApi from '../services/authApi';

vi.mock('../services/authApi');

function renderLoginPage() {
  vi.mocked(authApi.fetchCurrentUser).mockResolvedValue(null);
  return render(
    <MemoryRouter>
      <AuthProvider>
        <LoginPage />
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe('LoginPage', () => {
  beforeEach(() => vi.clearAllMocks());

  it('disables submit until email and password are filled', async () => {
    renderLoginPage();
    const button = await screen.findByRole('button', { name: 'Sign in' });
    expect(button).toBeDisabled();

    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.com' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } });
    expect(button).not.toBeDisabled();
  });

  it('shows an error message when login fails', async () => {
    vi.mocked(authApi.login).mockRejectedValue(new Error('Incorrect email or password'));
    renderLoginPage();

    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.com' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'wrong-pass' } });
    fireEvent.click(await screen.findByRole('button', { name: 'Sign in' }));

    expect(await screen.findByText('Incorrect email or password')).toBeInTheDocument();
  });

  it('switches to the register form and requires a full name', async () => {
    renderLoginPage();
    fireEvent.click(screen.getByText("Don't have an account? Register"));

    const button = screen.getByRole('button', { name: 'Create account' });
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.com' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } });
    expect(button).toBeDisabled();

    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'Jane Doe' } });
    expect(button).not.toBeDisabled();
  });
});
