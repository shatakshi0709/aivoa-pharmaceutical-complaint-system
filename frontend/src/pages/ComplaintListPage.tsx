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
    <section className="panel">
      <div className="section-header">
        <h2 className="section-title">Complaints</h2>
        <Link to="/complaints/new" className="primary-btn">
          + New Complaint
        </Link>
      </div>

      {error && <div className="error-box">{error}</div>}

      {loading ? (
        <p className="empty-state">Loading complaints...</p>
      ) : complaints.length === 0 ? (
        <p className="empty-state">No complaints yet. Create the first one to get started.</p>
      ) : (
        <table className="complaint-table">
          <thead>
            <tr>
              <th>Complaint #</th>
              <th>Customer</th>
              <th>Product</th>
              <th>Status</th>
              <th>Created</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {complaints.map((complaint) => (
              <tr key={complaint.id}>
                <td>
                  <Link to={`/complaints/${complaint.id}`}>{complaint.complaint_number}</Link>
                </td>
                <td>{complaint.customer_name}</td>
                <td>{complaint.product_name}</td>
                <td>
                  <span className={`badge status-${complaint.status.toLowerCase()}`}>{complaint.status}</span>
                </td>
                <td>{new Date(complaint.created_at).toLocaleDateString()}</td>
                <td>
                  {user?.role === 'ADMIN' && (
                    <button
                      className="link-btn danger"
                      onClick={() => handleDelete(complaint.id)}
                      disabled={deletingId === complaint.id}
                    >
                      {deletingId === complaint.id ? 'Deleting...' : 'Delete'}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

export default ComplaintListPage;
