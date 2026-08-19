import { render, screen } from '@testing-library/react';
import { Provider } from 'react-redux';
import { MemoryRouter } from 'react-router-dom';
import { vi } from 'vitest';
import store from './store/store';
import App from './App';
import { AuthProvider } from './auth/AuthContext';
import * as authApi from './services/authApi';

vi.mock('./services/authApi');

function renderApp(initialPath = '/') {
  authApi.fetchCurrentUser.mockResolvedValue(null);
  return render(
    <Provider store={store}>
      <MemoryRouter initialEntries={[initialPath]}>
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    </Provider>,
  );
}

describe('App', () => {
  it('redirects an unauthenticated visitor to the login screen', async () => {
    renderApp('/complaints');

    expect(await screen.findByRole('heading', { name: 'AIVOA' })).toBeInTheDocument();
  });
});
