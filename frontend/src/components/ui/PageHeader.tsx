import type { ReactNode } from 'react';

export interface PageHeaderProps {
  title: string;
  description: string;
  eyebrow?: ReactNode;
  actions?: ReactNode;
  meta?: ReactNode;
}

export function PageHeader({ title, description, eyebrow, actions, meta }: PageHeaderProps) {
  return (
    <div className="flex flex-col md:flex-row md:items-end justify-between gap-4 pb-1">
      <div className="min-w-0">
        {eyebrow && <div className="mb-2">{eyebrow}</div>}
        <h1 className="text-2xl sm:text-[28px] font-bold tracking-tight text-[var(--text-primary)] leading-tight">
          {title}
        </h1>
        <p className="text-sm text-[var(--text-secondary)] mt-1 max-w-2xl leading-relaxed">{description}</p>
        {meta && <div className="mt-2.5 flex flex-wrap items-center gap-2">{meta}</div>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2.5 shrink-0">{actions}</div>}
    </div>
  );
}
