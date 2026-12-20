import { useEffect, useRef, useState, type ReactNode } from 'react';

export interface DropdownProps {
  trigger: (open: boolean) => ReactNode;
  align?: 'left' | 'right';
  widthClass?: string;
  children: (close: () => void) => ReactNode;
}

export function Dropdown({ trigger, align = 'right', widthClass = 'w-56', children }: DropdownProps) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (e: MouseEvent) => {
      if (!containerRef.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  return (
    <div ref={containerRef} className="relative inline-flex">
      <div onClick={() => setOpen((o) => !o)}>{trigger(open)}</div>
      {open && (
        <div
          className={`animate-dropdown absolute top-full mt-2 z-40 ${widthClass} ${
            align === 'right' ? 'right-0' : 'left-0'
          } rounded-xl bg-[var(--bg-elevated)] border border-[var(--border-default)] shadow-xl p-1.5`}
        >
          {children(() => setOpen(false))}
        </div>
      )}
    </div>
  );
}
