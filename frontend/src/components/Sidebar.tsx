import { NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  ShieldCheck,
  Database,
  AlertTriangle,
  ClipboardList,
  LockKeyhole,
  Network,
  LogOut,
  FileBarChart2,
  PanelLeftClose,
  PanelLeftOpen,
  X,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { getUserInitials } from '../lib/api';
import { Tooltip } from './ui/Tooltip';

interface SidebarProps {
  collapsed: boolean;
  onToggleCollapse: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export default function Sidebar({
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
}: SidebarProps) {
  const { user, logout } = useAuth();
  const isStaff = user?.role !== 'customer';

  const groups = [
    {
      label: 'Governance',
      items: [
        { name: 'Dashboard', path: '/', icon: LayoutDashboard, show: true },
        { name: 'Consent Management', path: '/consent', icon: ShieldCheck, show: true },
        { name: 'Data Erasure', path: '/erasure', icon: Database, show: true },
        { name: 'Data Lineage', path: '/lineage', icon: Network, show: true },
      ],
    },
    {
      label: 'Security & Evidence',
      items: [
        { name: 'Breach Intelligence', path: '/breach', icon: AlertTriangle, show: isStaff },
        { name: 'Audit Logs', path: '/audit-logs', icon: ClipboardList, show: true },
        { name: 'Reports', path: '/reports', icon: FileBarChart2, show: isStaff },
      ],
    },
  ];

  const roleBadgeColor =
    user?.role === 'admin'
      ? 'bg-cyan-500/20 text-cyan-300 border-cyan-400/30'
      : user?.role === 'responder'
      ? 'bg-amber-500/20 text-amber-300 border-amber-400/30'
      : user?.role === 'operator'
      ? 'bg-teal-500/20 text-teal-300 border-teal-400/30'
      : 'bg-emerald-500/20 text-emerald-300 border-emerald-400/30';

  const renderContent = (isMobileDrawer: boolean) => {
    const isNarrow = collapsed && !isMobileDrawer;

    return (
      <div className="flex flex-col h-full bg-[#0B1220] text-slate-100 select-none">
        {/* Brand Header */}
        <div
          className={`h-16 flex items-center border-b border-white/[0.08] shrink-0 ${
            isNarrow ? 'justify-center px-2' : 'justify-between px-4'
          }`}
        >
          <div className={`flex items-center gap-2.5 min-w-0 ${isNarrow ? 'justify-center' : ''}`}>
            <div className="h-9 w-9 rounded-xl bg-gradient-to-br from-[#06B6D4] to-[#14B8A6] flex items-center justify-center text-[#0B1220] shadow-md shadow-cyan-500/20 shrink-0">
              <LockKeyhole size={19} strokeWidth={2.4} />
            </div>
            {!isNarrow && (
              <div className="min-w-0">
                <p className="text-[15px] font-bold tracking-tight text-white leading-tight truncate">
                  RevokeMap
                </p>
                <p className="text-[10px] tracking-[0.08em] text-cyan-300/80 font-medium truncate">
                  The Consent Paradox
                </p>
              </div>
            )}
          </div>

          {isMobileDrawer ? (
            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Close navigation"
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition-colors cursor-pointer"
            >
              <X size={18} />
            </button>
          ) : !isNarrow ? (
            <button
              type="button"
              onClick={onToggleCollapse}
              aria-label="Collapse sidebar"
              title="Collapse sidebar"
              className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition-colors cursor-pointer"
            >
              <PanelLeftClose size={16} />
            </button>
          ) : null}
        </div>

        {/* Expand button when collapsed */}
        {isNarrow && (
          <div className="flex justify-center pt-3">
            <Tooltip label="Expand sidebar" side="right">
              <button
                type="button"
                onClick={onToggleCollapse}
                aria-label="Expand sidebar"
                className="p-2 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition-colors cursor-pointer"
              >
                <PanelLeftOpen size={17} />
              </button>
            </Tooltip>
          </div>
        )}

        {/* Nav Groups */}
        <nav
          aria-label="Main navigation"
          className={`flex-1 py-4 space-y-5 ${isNarrow ? 'px-2.5 overflow-visible' : 'px-3 overflow-y-auto sidebar-scroll'}`}
        >
          {groups.map((group) => {
            const visible = group.items.filter((i) => i.show);
            if (visible.length === 0) return null;
            return (
              <div key={group.label}>
                {!isNarrow ? (
                  <p className="px-3 mb-2 text-[10px] font-semibold uppercase tracking-[0.12em] text-slate-500">
                    {group.label}
                  </p>
                ) : (
                  <div className="mx-2 mb-2 border-t border-white/[0.08]" />
                )}
                <div className="space-y-1">
                  {visible.map((item) => {
                    const Icon = item.icon;
                    return (
                      <Tooltip key={item.path} label={item.name} side="right" disabled={!isNarrow}>
                        <NavLink
                          to={item.path}
                          end={item.path === '/'}
                          onClick={isMobileDrawer ? onCloseMobile : undefined}
                          className={({ isActive }) =>
                            `group relative flex items-center rounded-xl text-[13px] font-medium transition-all duration-150 w-full ${
                              isNarrow ? 'justify-center h-10 w-10 mx-auto' : 'gap-3 px-3 py-2.5'
                            } ${
                              isActive
                                ? 'bg-[#111C32] text-white shadow-sm ring-1 ring-white/[0.08]'
                                : 'text-slate-400 hover:text-slate-100 hover:bg-white/[0.05]'
                            }`
                          }
                        >
                          {({ isActive }) => (
                            <>
                              {isActive && (
                                <span
                                  aria-hidden="true"
                                  className="absolute left-0 top-1/2 -translate-y-1/2 h-5 w-[3px] rounded-r-full bg-[#06B6D4]"
                                />
                              )}
                              <Icon
                                size={18}
                                className={`shrink-0 transition-colors ${
                                  isActive ? 'text-[#06B6D4]' : 'text-slate-400 group-hover:text-slate-200'
                                }`}
                              />
                              {!isNarrow && <span className="truncate">{item.name}</span>}
                            </>
                          )}
                        </NavLink>
                      </Tooltip>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </nav>

        {/* Bottom User Card */}
        <div className={`border-t border-white/[0.08] shrink-0 ${isNarrow ? 'p-2.5 space-y-2' : 'p-3.5 space-y-2.5'}`}>

          {user && (
            <div
              className={`rounded-xl bg-[#111C32] border border-white/[0.08] ${
                isNarrow ? 'p-1.5 flex flex-col items-center gap-2' : 'p-3'
              }`}
            >
              <div className={`flex items-center ${isNarrow ? 'justify-center' : 'gap-2.5'}`}>
                <Tooltip label={`${user.display_name} (${user.role})`} side="right" disabled={!isNarrow}>
                  <div className="h-8 w-8 rounded-lg bg-gradient-to-br from-[#06B6D4] to-[#14B8A6] flex items-center justify-center text-[#0B1220] font-bold text-xs shrink-0">
                    {getUserInitials(user.display_name, user.username)}
                  </div>
                </Tooltip>
                {!isNarrow && (
                  <div className="min-w-0 flex-1">
                    <p className="text-xs font-semibold text-white truncate">{user.display_name}</p>
                    <span
                      className={`inline-flex mt-0.5 px-1.5 py-[1px] rounded text-[9px] font-bold uppercase tracking-wider border ${roleBadgeColor}`}
                    >
                      {user.role}
                    </span>
                  </div>
                )}
              </div>

              {isNarrow ? (
                <Tooltip label="Sign out" side="right">
                  <button
                    type="button"
                    onClick={logout}
                    aria-label="Sign out"
                    className="h-8 w-8 rounded-lg flex items-center justify-center text-slate-400 hover:text-red-300 hover:bg-red-500/15 transition-colors cursor-pointer"
                  >
                    <LogOut size={15} />
                  </button>
                </Tooltip>
              ) : (
                <button
                  type="button"
                  onClick={logout}
                  className="mt-2.5 w-full flex items-center justify-center gap-1.5 py-1.5 rounded-lg text-xs font-medium text-slate-300 bg-white/[0.05] hover:bg-red-500/15 hover:text-red-300 border border-white/[0.08] hover:border-red-400/30 transition-colors cursor-pointer"
                >
                  <LogOut size={13} />
                  Sign out
                </button>
              )}
            </div>
          )}
        </div>
      </div>
    );
  };

  return (
    <>
      {/* Desktop Collapsible Sidebar */}
      <aside
        className={`hidden lg:flex flex-col shrink-0 sticky top-0 h-screen z-30 border-r border-white/[0.06] transition-[width] duration-200 ease-out ${
          collapsed ? 'w-[76px]' : 'w-64'
        }`}
      >
        {renderContent(false)}
      </aside>

      {/* Mobile Navigation Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-[60] lg:hidden flex" role="dialog" aria-modal="true" aria-label="Mobile navigation">
          <div
            className="animate-overlay absolute inset-0 bg-[#0B1220]/60 backdrop-blur-[2px]"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-10 w-[272px] max-w-[85vw] h-full shadow-2xl border-r border-white/10">
            {renderContent(true)}
          </aside>
        </div>
      )}
    </>
  );
}
