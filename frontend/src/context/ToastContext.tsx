import { createContext, useCallback, useContext, useState, type ReactNode } from 'react';
import { CheckCircle2, XCircle, Info, AlertTriangle, X } from 'lucide-react';

export type ToastVariant = 'success' | 'error' | 'info' | 'warning';

interface ToastItem {
  id: string;
  title: string;
  message?: string;
  variant: ToastVariant;
  duration: number;
}

interface ToastContextValue {
  toast: (variant: ToastVariant, title: string, message?: string, duration?: number) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

const VARIANT_CONFIG: Record<
  ToastVariant,
  { accent: string; bar: string; iconBg: string; icon: typeof Info; role: 'status' | 'alert' }
> = {
  success: {
    accent: 'border-[#16A34A]/30',
    bar: 'bg-[#16A34A]',
    iconBg: 'bg-[#16A34A]/12 text-[#16A34A]',
    icon: CheckCircle2,
    role: 'status',
  },
  error: {
    accent: 'border-[#EF4444]/35',
    bar: 'bg-[#EF4444]',
    iconBg: 'bg-[#EF4444]/12 text-[#EF4444]',
    icon: XCircle,
    role: 'alert',
  },
  warning: {
    accent: 'border-[#F59E0B]/35',
    bar: 'bg-[#F59E0B]',
    iconBg: 'bg-[#F59E0B]/15 text-[#D97706] dark:text-[#F59E0B]',
    icon: AlertTriangle,
    role: 'status',
  },
  info: {
    accent: 'border-[#06B6D4]/35',
    bar: 'bg-[#06B6D4]',
    iconBg: 'bg-[#06B6D4]/12 text-[#0891B2] dark:text-[#22D3EE]',
    icon: Info,
    role: 'status',
  },
};

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const dismiss = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const toast = useCallback(
    (variant: ToastVariant, title: string, message?: string, duration = 4200) => {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      setToasts((prev) => [...prev.slice(-3), { id, title, message, variant, duration }]);
      window.setTimeout(() => dismiss(id), duration);
    },
    [dismiss]
  );

  return (
    <ToastContext.Provider value={{ toast }}>
      {children}
      <div
        aria-live="polite"
        aria-atomic="false"
        className="fixed bottom-5 right-5 z-[100] flex flex-col gap-2.5 w-[min(390px,calc(100vw-2rem))] pointer-events-none"
      >
        {toasts.map((t) => {
          const cfg = VARIANT_CONFIG[t.variant];
          const Icon = cfg.icon;
          return (
            <div
              key={t.id}
              role={cfg.role}
              className={`pointer-events-auto animate-toast relative overflow-hidden rounded-xl border ${cfg.accent} bg-[var(--bg-elevated)] shadow-xl p-3.5 pr-9 flex items-start gap-3`}
            >
              <div className={`p-1.5 rounded-lg shrink-0 ${cfg.iconBg}`}>
                <Icon size={16} />
              </div>
              <div className="min-w-0 flex-1 pt-0.5">
                <p className="text-xs font-semibold text-[var(--text-primary)] leading-snug">{t.title}</p>
                {t.message && (
                  <p className="text-[11px] text-[var(--text-secondary)] mt-0.5 leading-relaxed">{t.message}</p>
                )}
              </div>
              <button
                type="button"
                onClick={() => dismiss(t.id)}
                className="absolute top-3 right-3 p-0.5 rounded-md text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-subtle)] transition-colors"
                aria-label="Dismiss notification"
              >
                <X size={14} />
              </button>
              <div
                className={`absolute bottom-0 left-0 right-0 h-[2px] origin-left ${cfg.bar} opacity-75`}
                style={{ animation: `toastProgress ${t.duration}ms linear forwards` }}
              />
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useToast() {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error('useToast must be used inside ToastProvider');
  return ctx;
}
