import { useState } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { LockKeyhole, Loader2 } from 'lucide-react';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ThemeProvider } from './context/ThemeContext';
import { ToastProvider } from './context/ToastContext';
import LoginView from './components/LoginView';
import Sidebar from './components/Sidebar';
import TopBar from './components/TopBar';
import Dashboard from './pages/Dashboard';
import Consent from './pages/Consent';
import Lineage from './pages/Lineage';
import Erasure from './pages/Erasure';
import Breach from './pages/Breach';
import AuditLogs from './pages/AuditLogs';
import Reports from './pages/Reports';

const SIDEBAR_STORAGE_KEY = 'consentguard_sidebar_collapsed';

function ProtectedShell() {
  const { user, loading } = useAuth();
  const location = useLocation();
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() => {
    try {
      return localStorage.getItem(SIDEBAR_STORAGE_KEY) === '1';
    } catch {
      return false;
    }
  });
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const toggleSidebar = () => {
    setSidebarCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(SIDEBAR_STORAGE_KEY, next ? '1' : '0');
      } catch {
        // ignore storage restrictions
      }
      return next;
    });
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-[var(--bg-canvas)] flex flex-col items-center justify-center gap-3 p-6">
        <div className="h-12 w-12 rounded-2xl bg-[#0B1220] flex items-center justify-center text-[#06B6D4] shadow-lg">
          <LockKeyhole size={24} />
        </div>
        <div className="flex items-center gap-2 text-xs font-medium text-[var(--text-secondary)]">
          <Loader2 size={14} className="animate-spin text-[#06B6D4]" />
          Verifying signed governance session...
        </div>
      </div>
    );
  }

  if (!user) {
    return <LoginView />;
  }

  return (
    <div className="flex min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <Sidebar
        collapsed={sidebarCollapsed}
        onToggleCollapse={toggleSidebar}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />
      <div className="flex-1 flex flex-col min-w-0">
        <TopBar onOpenMobileMenu={() => setMobileMenuOpen(true)} />
        <main
          key={location.pathname}
          className="animate-fade-in flex-1 p-4 sm:p-6 lg:p-8 max-w-[1440px] w-full mx-auto"
        >
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/consent" element={<Consent />} />
            <Route path="/lineage" element={<Lineage />} />
            <Route path="/erasure" element={<Erasure />} />
            <Route path="/breach" element={user.role !== 'customer' ? <Breach /> : <Navigate to="/" replace />} />
            <Route path="/reports" element={user.role !== 'customer' ? <Reports /> : <Navigate to="/" replace />} />
            <Route path="/audit-logs" element={<AuditLogs />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}

export default function App() {
  return (
    <ThemeProvider>
      <ToastProvider>
        <AuthProvider>
          <BrowserRouter>
            <ProtectedShell />
          </BrowserRouter>
        </AuthProvider>
      </ToastProvider>
    </ThemeProvider>
  );
}
