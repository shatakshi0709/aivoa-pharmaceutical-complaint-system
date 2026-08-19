import { Link, Outlet, useNavigate } from 'react-router-dom';
import { useAuth } from '../auth/AuthContext';

function AppLayout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div>
          <p className="eyebrow">QMS OPERATIONS</p>
          <Link to="/complaints" className="app-title-link">
            <h1>LOG CUSTOMER COMPLAINT</h1>
          </Link>
        </div>
        <div className="header-right">
          <div className="header-badge">API &amp; FDF QUALITY ASSURANCE MODULE</div>
          {user && (
            <div className="user-badge">
              <span>{user.full_name}</span>
              <span className="role-pill">{user.role}</span>
              <button className="link-btn" onClick={handleLogout}>
                Log out
              </button>
            </div>
          )}
        </div>
      </header>

      <main className="workspace-shell">
        <Outlet />
      </main>
    </div>
  );
}

export default AppLayout;
