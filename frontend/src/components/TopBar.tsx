import { useEffect, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  ShieldCheck,
  ShieldAlert,
  Wifi,
  WifiOff,
  Menu,
  Sun,
  Moon,
  ChevronRight,
  LogOut,
  User as UserIcon,
  Database,
} from 'lucide-react';
import { api, getUserInitials } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { useTheme } from '../context/ThemeContext';
import { Badge, Dropdown } from './ui';

interface HealthInfo {
  status: string;
  data_root: string;
  audit_events: number;
}

const ROUTE_META: Record<string, { label: string; section: string }> = {
  '/': { label: 'Dashboard', section: 'Governance' },
  '/consent': { label: 'Consent Management', section: 'Governance' },
  '/erasure': { label: 'Data Erasure & Retention', section: 'Governance' },
  '/lineage': { label: 'PII Inventory & Lineage', section: 'Governance' },
  '/breach': { label: 'Breach Intelligence', section: 'Security & Evidence' },
  '/audit-logs': { label: 'Audit Logs', section: 'Security & Evidence' },
  '/reports': { label: 'Executive Reports', section: 'Security & Evidence' },
};

export default function TopBar({ onOpenMobileMenu }: { onOpenMobileMenu: () => void }) {
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const location = useLocation();
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [auditValid, setAuditValid] = useState<boolean | null>(null);

  useEffect(() => {
    let active = true;
    const poll = () => {
      api
        .get<HealthInfo>('/api/health')
        .then((res) => active && setHealth(res.data))
        .catch(() => active && setHealth(null));
      api
        .get<{ valid: boolean }>('/api/audit/verify')
        .then((res) => active && setAuditValid(res.data.valid))
        .catch(() => active && setAuditValid(null));
    };
    poll();
    const id = window.setInterval(poll, 15000);
    return () => {
      active = false;
      window.clearInterval(id);
    };
  }, []);

  const routeInfo = ROUTE_META[location.pathname] || { label: 'Overview', section: 'RevokeMap' };

  return (
    <header
      className="sticky top-0 z-20 h-16 px-4 sm:px-6 lg:px-8 border-b border-[var(--border-default)] backdrop-blur-md flex items-center justify-between gap-4"
      style={{ backgroundColor: 'var(--bg-topbar)' }}
    >
      {/* Left: Mobile toggle + Breadcrumb */}
      <div className="flex items-center gap-3 min-w-0">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          className="lg:hidden p-2 -ml-1 rounded-lg text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-subtle)] transition-colors cursor-pointer"
        >
          <Menu size={20} />
        </button>

        <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-xs min-w-0">
          <span className="hidden sm:inline text-[var(--text-muted)] font-medium">RevokeMap</span>
          <ChevronRight size={13} className="hidden sm:inline text-[var(--text-muted)] shrink-0" />
          <span className="hidden md:inline text-[var(--text-secondary)] font-medium truncate">
            {routeInfo.section}
          </span>
          <ChevronRight size={13} className="hidden md:inline text-[var(--text-muted)] shrink-0" />
          <span className="font-semibold text-[var(--text-primary)] truncate">{routeInfo.label}</span>
        </nav>
      </div>

      {/* Right: Live status pills + Theme + Demo CTA + Account menu */}
      <div className="flex items-center gap-2 sm:gap-2.5 shrink-0">
        <div
          className={`hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold border ${
            health
              ? 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-500/15 dark:text-emerald-300 dark:border-emerald-500/30'
              : 'bg-red-50 text-red-700 border-red-200 dark:bg-red-500/15 dark:text-red-300 dark:border-red-500/30'
          }`}
        >
          {health ? (
            <>
              <span className="h-1.5 w-1.5 rounded-full bg-[#16A34A] animate-pulse" />
              <Wifi size={12} />
              <span>API Online</span>
            </>
          ) : (
            <>
              <WifiOff size={12} />
              <span>Offline</span>
            </>
          )}
        </div>

        {health && (
          <div className="hidden xl:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-mono text-[var(--text-secondary)] bg-[var(--bg-subtle)] border border-[var(--border-default)]">
            <Database size={11} className="text-[#06B6D4]" />
            {health.data_root}
          </div>
        )}

        {auditValid !== null && (
          <Link to="/audit-logs" className="hidden md:inline-flex">
            <Badge tone={auditValid ? 'info' : 'danger'} dot>
              {auditValid ? <ShieldCheck size={12} /> : <ShieldAlert size={12} />}
              <span>{auditValid ? 'Chain Verified' : 'Tamper Alert'}</span>
            </Badge>
          </Link>
        )}

        <button
          type="button"
          onClick={toggleTheme}
          aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} mode`}
          title={`Switch to ${theme === 'light' ? 'dark' : 'light'} mode`}
          className="h-8 w-8 rounded-lg border border-[var(--border-default)] bg-[var(--bg-card)] hover:bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] flex items-center justify-center transition-colors cursor-pointer"
        >
          {theme === 'light' ? <Moon size={15} /> : <Sun size={15} />}
        </button>

        {user && (
          <Dropdown
            align="right"
            widthClass="w-56"
            trigger={() => (
              <button
                type="button"
                aria-label="Account menu"
                className="flex items-center gap-2 pl-1 pr-2 py-1 rounded-lg border border-[var(--border-default)] bg-[var(--bg-card)] hover:bg-[var(--bg-subtle)] transition-colors cursor-pointer"
              >
                <div className="h-6 w-6 rounded-md bg-gradient-to-br from-[#06B6D4] to-[#14B8A6] text-[#0B1220] font-bold text-[10px] flex items-center justify-center">
                  {getUserInitials(user.display_name, user.username)}
                </div>
                <span className="hidden lg:inline text-xs font-semibold text-[var(--text-primary)] max-w-[140px] truncate">
                  {user.display_name}
                </span>
              </button>
            )}
          >
            {(close) => (
              <div className="space-y-1">
                <div className="px-2.5 py-2 border-b border-[var(--border-subtle)] mb-1">
                  <p className="text-xs font-semibold text-[var(--text-primary)] truncate">{user.display_name}</p>
                  <p className="text-[11px] text-[var(--text-secondary)] flex items-center gap-1.5 mt-0.5 capitalize">
                    <UserIcon size={11} /> {user.role}
                    {user.subject_id && <span className="font-mono text-[#06B6D4]">({user.subject_id})</span>}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    close();
                    logout();
                  }}
                  className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs font-medium text-[#DC2626] dark:text-[#F87171] hover:bg-red-50 dark:hover:bg-red-500/15 transition-colors cursor-pointer"
                >
                  <LogOut size={14} />
                  Sign out
                </button>
              </div>
            )}
          </Dropdown>
        )}
      </div>
    </header>
  );
}
