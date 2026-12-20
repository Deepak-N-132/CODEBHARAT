import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { ArrowUpRight } from 'lucide-react';

export type StatAccent = 'cyan' | 'teal' | 'success' | 'warning' | 'danger' | 'navy' | 'slate';

export interface StatCardProps {
  label: string;
  value: string | number;
  description?: string;
  icon: ReactNode;
  accent?: StatAccent;
  to?: string;
  onClick?: () => void;
  status?: ReactNode;
  active?: boolean;
  compact?: boolean;
}

const ACCENT_ICON: Record<StatAccent, string> = {
  cyan: 'bg-cyan-50 text-[#0891B2] border-cyan-100 dark:bg-cyan-500/15 dark:text-cyan-300 dark:border-cyan-500/25',
  teal: 'bg-teal-50 text-[#0F766E] border-teal-100 dark:bg-teal-500/15 dark:text-teal-300 dark:border-teal-500/25',
  success: 'bg-emerald-50 text-[#15803D] border-emerald-100 dark:bg-emerald-500/15 dark:text-emerald-300 dark:border-emerald-500/25',
  warning: 'bg-amber-50 text-[#B45309] border-amber-100 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-500/25',
  danger: 'bg-red-50 text-[#DC2626] border-red-100 dark:bg-red-500/15 dark:text-red-300 dark:border-red-500/25',
  navy: 'bg-[#0B1220]/6 text-[#0B1220] border-[#0B1220]/10 dark:bg-slate-700/50 dark:text-slate-100 dark:border-slate-600',
  slate: 'bg-slate-100 text-slate-600 border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700',
};

export function StatCard({
  label,
  value,
  description,
  icon,
  accent = 'cyan',
  to,
  onClick,
  status,
  active = false,
  compact = false,
}: StatCardProps) {
  const interactive = Boolean(to || onClick);
  const content = (
    <>
      <div className="flex items-start justify-between gap-2.5 w-full">
        <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--text-secondary)] leading-snug pt-0.5">
          {label}
        </p>
        <div className={`${compact ? 'p-1.5 rounded-lg' : 'p-2 rounded-xl'} border shrink-0 ${ACCENT_ICON[accent]}`}>
          {icon}
        </div>
      </div>

      <div className={`${compact ? 'mt-2' : 'mt-3'} flex items-baseline gap-2 flex-wrap`}>
        <p
          className={`${
            compact ? 'text-2xl' : 'text-3xl'
          } font-bold tracking-tight text-[var(--text-primary)] tabular-nums leading-none`}
        >
          {value}
        </p>
        {status}
      </div>

      {(description || interactive) && (
        <div className={`${compact ? 'mt-2' : 'mt-3'} flex items-center justify-between gap-2 text-xs text-[var(--text-secondary)] w-full`}>
          <span className="truncate">{description || '\u00A0'}</span>
          {interactive && (
            <ArrowUpRight
              size={14}
              className="shrink-0 text-[var(--text-muted)] group-hover:text-[#06B6D4] group-hover:translate-x-0.5 group-hover:-translate-y-0.5 transition-all"
            />
          )}
        </div>
      )}
    </>
  );

  const classes = `cg-card rounded-2xl ${
    compact ? 'p-4' : 'p-5'
  } flex flex-col justify-between h-full text-left ${
    interactive ? 'cg-card-hover group cursor-pointer' : ''
  } ${active ? 'ring-2 ring-[#06B6D4]/60 border-[#06B6D4]' : ''}`;

  if (to) {
    return (
      <Link to={to} className={classes}>
        {content}
      </Link>
    );
  }
  if (onClick) {
    return (
      <button type="button" onClick={onClick} className={`${classes} w-full`}>
        {content}
      </button>
    );
  }
  return <div className={classes}>{content}</div>;
}
