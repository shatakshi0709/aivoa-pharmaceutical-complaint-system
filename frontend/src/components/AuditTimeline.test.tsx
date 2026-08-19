import { render, screen, fireEvent } from '@testing-library/react';
import { vi } from 'vitest';
import AuditTimeline from './AuditTimeline';
import * as complaintApi from '../services/complaintApi';

vi.mock('../services/complaintApi');

const SAMPLE_EVENTS = [
  {
    id: 3,
    complaint_id: 1,
    actor_user_id: 5,
    actor_name: 'Jane Reviewer',
    event_type: 'QMS_COMMITTED',
    details: { ledger_reference: 'QMS-000003' },
    created_at: '2026-01-03T10:00:00Z',
  },
  {
    id: 2,
    complaint_id: 1,
    actor_user_id: 5,
    actor_name: 'Jane Reviewer',
    event_type: 'AI_ANALYSIS_COMPLETED',
    details: { classification: 'Product Defect - Discoloration', severity: 'Major', risk_level: 'High' },
    created_at: '2026-01-02T10:00:00Z',
  },
  {
    id: 1,
    complaint_id: 1,
    actor_user_id: 4,
    actor_name: 'Sam Submitter',
    event_type: 'COMPLAINT_CREATED',
    details: { source: 'Pharmacy' },
    created_at: '2026-01-01T10:00:00Z',
  },
];

describe('AuditTimeline', () => {
  beforeEach(() => vi.clearAllMocks());

  it('renders nothing when there is no complaint id', () => {
    const { container } = render(<AuditTimeline complaintId={null} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('is collapsed by default and expands when the toggle is clicked', () => {
    vi.mocked(complaintApi.default.getAuditHistory).mockResolvedValue({ items: [] });
    render(<AuditTimeline complaintId={1} />);
    expect(screen.queryByText(/No audit events yet/i)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Show' }));
    expect(screen.getByRole('button', { name: 'Hide' })).toBeInTheDocument();
  });

  it('shows a loading state while fetching, once expanded', () => {
    vi.mocked(complaintApi.default.getAuditHistory).mockImplementation(() => new Promise(() => {}));
    render(<AuditTimeline complaintId={1} />);
    fireEvent.click(screen.getByRole('button', { name: 'Show' }));
    expect(screen.getByText(/Loading audit history/i)).toBeInTheDocument();
  });

  it('shows an empty state when there are no events, once expanded', async () => {
    vi.mocked(complaintApi.default.getAuditHistory).mockResolvedValue({ items: [] });
    render(<AuditTimeline complaintId={1} />);
    fireEvent.click(screen.getByRole('button', { name: 'Show' }));
    expect(await screen.findByText(/No audit events yet/i)).toBeInTheDocument();
  });

  it('shows an error state if the fetch fails, once expanded', async () => {
    vi.mocked(complaintApi.default.getAuditHistory).mockRejectedValue(new Error('Failed to load'));
    render(<AuditTimeline complaintId={1} />);
    fireEvent.click(screen.getByRole('button', { name: 'Show' }));
    expect(await screen.findByText('Failed to load')).toBeInTheDocument();
  });

  it('renders each event with its label, actor, and timestamp, once expanded', async () => {
    vi.mocked(complaintApi.default.getAuditHistory).mockResolvedValue({ items: SAMPLE_EVENTS });
    render(<AuditTimeline complaintId={1} />);
    fireEvent.click(screen.getByRole('button', { name: 'Show' }));

    expect(await screen.findByText('Committed to QMS Ledger')).toBeInTheDocument();
    expect(screen.getByText('AI Analysis Completed')).toBeInTheDocument();
    expect(screen.getByText('Complaint Created')).toBeInTheDocument();

    expect(screen.getAllByText('Jane Reviewer').length).toBeGreaterThan(0);
    expect(screen.getByText('Sam Submitter')).toBeInTheDocument();

    expect(screen.getByText(/QMS-000003/)).toBeInTheDocument();
  });

  it('does not expose raw JSON or database-style objects to the user', async () => {
    vi.mocked(complaintApi.default.getAuditHistory).mockResolvedValue({ items: SAMPLE_EVENTS });
    const { container } = render(<AuditTimeline complaintId={1} />);
    fireEvent.click(screen.getByRole('button', { name: 'Show' }));
    await screen.findByText('Committed to QMS Ledger');

    expect(container.textContent).not.toMatch(/\{".*":/); // no raw JSON blob rendered
  });

  it('refetches when refreshToken changes', async () => {
    vi.mocked(complaintApi.default.getAuditHistory).mockResolvedValue({ items: [] });
    const { rerender } = render(<AuditTimeline complaintId={1} refreshToken={1} />);
    fireEvent.click(screen.getByRole('button', { name: 'Show' }));
    await screen.findByText(/No audit events yet/i);

    rerender(<AuditTimeline complaintId={1} refreshToken={2} />);
    expect(complaintApi.default.getAuditHistory).toHaveBeenCalledTimes(2);
  });
});
