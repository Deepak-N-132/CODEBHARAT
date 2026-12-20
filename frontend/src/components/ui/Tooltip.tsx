import type { ReactNode } from 'react';

export function Tooltip({
  label,
  side = 'right',
  disabled = false,
  children,
}: {
  label: string;
  side?: 'right' | 'top' | 'bottom';
  disabled?: boolean;
  children: ReactNode;
}) {
  if (disabled) return <>{children}</>;

  const posClasses =
    side === 'right'
      ? 'left-full top-1/2 -translate-y-1/2 ml-2.5'
      : side === 'top'
      ? 'bottom-full left-1/2 -translate-x-1/2 mb-2'
      : 'top-full left-1/2 -translate-x-1/2 mt-2';

  return (
    <div className="relative group/tip flex">
      {children}
      <span
        role="tooltip"
        className={`pointer-events-none absolute ${posClasses} z-50 px-2.5 py-1 rounded-lg bg-[#0B1220] text-white text-[11px] font-medium whitespace-nowrap shadow-lg border border-white/10 opacity-0 scale-95 group-hover/tip:opacity-100 group-hover/tip:scale-100 group-focus-within/tip:opacity-100 group-focus-within/tip:scale-100 transition-all duration-150`}
      >
        {label}
      </span>
    </div>
  );
}
