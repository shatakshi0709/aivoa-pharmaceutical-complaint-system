import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import complaintApi from '../services/complaintApi';
import { useAuth } from '../auth/AuthContext';

interface ComplaintSummary {
  id: number;
  complaint_number: string;
  customer_name: string;
  product_name: string;
  status: string;
  created_at: string;
}

function ComplaintListPage() {
  const { user } = useAuth();
  const [complaints, setComplaints] = useState<ComplaintSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);

  const loadComplaints = () => {
    setLoading(true);
    setError(null);
    complaintApi
      .listComplaints()
      .then((body: { items: ComplaintSummary[] }) => setComplaints(body.items))
      .catch((err: Error) => setError(err.message))
      .finally(() => setLoading(false));
  };

  useEffect(loadComplaints, []);

  const handleDelete = async (id: number) => {
    if (!window.confirm('Delete this complaint? This can only be undone by an administrator.')) return;
    setDeletingId(id);
    try {
      await complaintApi.deleteComplaint(id);
      setComplaints((prev) => prev.filter((c) => c.id !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete complaint');
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <section className="panel complaint-list-panel">
      <div className="section-header complaint-list-header">
        <div className="page-heading">
          <h2 className="section-title">Complaints</h2>
          {!loading && !error && (
            <span className="badge complaint-count-badge">
              {complaints.length} {complaints.length === 1 ? 'complaint' : 'complaints'}
            </span>
          )}
        </div>
        <Link to="/complaints/new" className="primary-btn">
          + New Complaint
        </Link>
      </div>

      {error && <div className="error-box">{error}</div>}

      {loading ? (
        <p className="empty-state">Loading complaints...</p>
      ) : complaints.length === 0 ? (
        <div className="complaint-empty-state">
          <p className="complaint-empty-title">No complaints yet</p>
          <p className="complaint-empty-hint">Create the first one to get started.</p>
          <Link to="/complaints/new" className="primary-btn">
            + New Complaint
          </Link>
        </div>
      ) : (
        <ul className="complaint-list">
          {complaints.map((complaint) => (
            <li key={complaint.id} className="complaint-card">
              <div className="complaint-card-main">
                <Link to={`/complaints/${complaint.id}`} className="complaint-card-number">
                  {complaint.complaint_number}
                </Link>
                <p className="complaint-card-subline">
                  {complaint.customer_name} &middot; {complaint.product_name}
                </p>
              </div>
              <div className="complaint-card-meta">
                <span className={`badge status-${complaint.status.toLowerCase()}`}>{complaint.status}</span>
                <span className="complaint-card-date">{new Date(complaint.created_at).toLocaleDateString()}</span>
                {user?.role === 'ADMIN' && (
                  <button
                    className="link-btn danger"
                    onClick={() => handleDelete(complaint.id)}
                    disabled={deletingId === complaint.id}
                  >
                    {deletingId === complaint.id ? 'Deleting...' : 'Delete'}
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export default ComplaintListPage;
