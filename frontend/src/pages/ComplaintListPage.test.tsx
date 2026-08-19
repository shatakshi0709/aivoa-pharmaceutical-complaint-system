import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { vi } from 'vitest';
import ComplaintListPage from './ComplaintListPage';
import { AuthProvider } from '../auth/AuthContext';
import * as authApi from '../services/authApi';
import * as complaintApi from '../services/complaintApi';

vi.mock('../services/authApi');
vi.mock('../services/complaintApi');

const SAMPLE_COMPLAINTS = [
  {
    id: 1,
    complaint_number: 'CMP-0001',
    customer_name: 'Apollo Pharmacy',
    product_name: 'Amoxicillin Capsules',
    status: 'AI_ANALYZED',
    created_at: '2026-01-02T10:00:00Z',
  },
  {
    id: 2,
    complaint_number: 'CMP-0002',
    customer_name: 'City Hospital',
    product_name: 'Ibuprofen Tablets',
    status: 'COMMITTED',
    created_at: '2026-01-01T10:00:00Z',
  },
];

function renderPage(role: string = 'QA_REVIEWER') {
  vi.mocked(authApi.fetchCurrentUser).mockResolvedValue({
    id: 1,
    email: 'user@test.com',
    full_name: 'Test User',
    role: role as any,
    is_active: true,
    created_at: '2026-01-01T00:00:00Z',
  });

  return render(
    <MemoryRouter>
      <AuthProvider>
        <ComplaintListPage />
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe('ComplaintListPage', () => {
  beforeEach(() => vi.clearAllMocks());

  it('shows a clean, centered empty state with a prominent New Complaint action when there are none', async () => {
    vi.mocked(complaintApi.default.listComplaints).mockResolvedValue({ items: [] });
    renderPage();

    expect(await screen.findByText('No complaints yet')).toBeInTheDocument();
    expect(screen.getByText('Create the first one to get started.')).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: '+ New Complaint' }).length).toBeGreaterThan(0);
  });

  it('renders each complaint as a card with its data, status badge, and count', async () => {
    vi.mocked(complaintApi.default.listComplaints).mockResolvedValue({ items: SAMPLE_COMPLAINTS });
    renderPage();

    expect(await screen.findByText('2 complaints')).toBeInTheDocument();
    expect(screen.getByText('CMP-0001')).toBeInTheDocument();
    expect(screen.getByText('Apollo Pharmacy · Amoxicillin Capsules')).toBeInTheDocument();
    expect(screen.getByText('AI_ANALYZED')).toBeInTheDocument();
    expect(screen.getByText('CMP-0002')).toBeInTheDocument();
    expect(screen.getByText('City Hospital · Ibuprofen Tablets')).toBeInTheDocument();
    expect(screen.getByText('COMMITTED')).toBeInTheDocument();
  });

  it('only shows the delete action to an ADMIN', async () => {
    vi.mocked(complaintApi.default.listComplaints).mockResolvedValue({ items: SAMPLE_COMPLAINTS });
    renderPage('QA_REVIEWER');

    await screen.findByText('CMP-0001');
    expect(screen.queryByRole('button', { name: 'Delete' })).not.toBeInTheDocument();
  });

  it('lets an ADMIN delete a complaint, removing its card', async () => {
    vi.mocked(complaintApi.default.listComplaints).mockResolvedValue({ items: SAMPLE_COMPLAINTS });
    vi.mocked(complaintApi.default.deleteComplaint).mockResolvedValue(undefined);
    window.confirm = vi.fn(() => true);
    renderPage('ADMIN');

    await screen.findByText('CMP-0001');
    const deleteButtons = screen.getAllByRole('button', { name: 'Delete' });
    fireEvent.click(deleteButtons[0]);

    await waitFor(() => expect(complaintApi.default.deleteComplaint).toHaveBeenCalledWith(1));
    await waitFor(() => expect(screen.queryByText('CMP-0001')).not.toBeInTheDocument());
    expect(screen.getByText('CMP-0002')).toBeInTheDocument();
  });

  it('shows an error message if loading complaints fails', async () => {
    vi.mocked(complaintApi.default.listComplaints).mockRejectedValue(new Error('Network error'));
    renderPage();

    expect(await screen.findByText('Network error')).toBeInTheDocument();
  });
});
