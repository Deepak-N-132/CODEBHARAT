import { useState, type ReactNode } from 'react';
import { AlertTriangle, CheckCircle2, Info, ShieldAlert, XCircle } from 'lucide-react';
import { Modal } from './Modal';
import { Button, type ButtonVariant } from './Button';

export type DialogVariant = 'confirm' | 'warning' | 'danger' | 'success' | 'error';

export interface ConfirmDialogProps {
  open: boolean;
  onClose: () => void;
  onConfirm?: () => void | Promise<void>;
  variant?: DialogVariant;
  title: string;
  subtitle?: string;
  description?: ReactNode;
  consequences?: string[];
  confirmLabel?: string;
  cancelLabel?: string;
  loading?: boolean;
  confirmInputExpected?: string;
  confirmInputLabel?: string;
  hideCancel?: boolean;
}

const VARIANT_META: Record<
  DialogVariant,
  { icon: typeof Info; iconClass: string; bgClass: string; btnVariant: ButtonVariant }
> = {
  confirm: {
    icon: Info,
    iconClass: 'text-[#06B6D4]',
    bgClass: 'bg-[#06B6D4]/12 border-[#06B6D4]/25',
    btnVariant: 'cyan',
  },
  warning: {
    icon: AlertTriangle,
    iconClass: 'text-[#D97706] dark:text-[#F59E0B]',
    bgClass: 'bg-[#F59E0B]/12 border-[#F59E0B]/25',
    btnVariant: 'danger',
  },
  danger: {
    icon: ShieldAlert,
    iconClass: 'text-[#EF4444]',
    bgClass: 'bg-[#EF4444]/12 border-[#EF4444]/25',
    btnVariant: 'danger',
  },
  success: {
    icon: CheckCircle2,
    iconClass: 'text-[#16A34A]',
    bgClass: 'bg-[#16A34A]/12 border-[#16A34A]/25',
    btnVariant: 'success',
  },
  error: {
    icon: XCircle,
    iconClass: 'text-[#EF4444]',
    bgClass: 'bg-[#EF4444]/12 border-[#EF4444]/25',
    btnVariant: 'primary',
  },
};

export function ConfirmDialog({
  open,
  onClose,
  onConfirm,
  variant = 'confirm',
  title,
  subtitle,
  description,
  consequences,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  loading = false,
  confirmInputExpected,
  confirmInputLabel,
  hideCancel = false,
}: ConfirmDialogProps) {
  const [typed, setTyped] = useState('');
  const meta = VARIANT_META[variant];
  const Icon = meta.icon;

  const handleClose = () => {
    setTyped('');
    onClose();
  };

  const inputSatisfied = !confirmInputExpected || typed.trim() === confirmInputExpected;

  return (
    <Modal
      open={open}
      onClose={loading ? () => {} : handleClose}
      closeOnOverlayClick={!loading}
      size="sm"
      title={title}
      subtitle={subtitle}
      icon={
        <div className={`p-2 rounded-xl border ${meta.bgClass}`}>
          <Icon size={20} className={meta.iconClass} />
        </div>
      }
      footer={
        <>
          {!hideCancel && (
            <Button variant="secondary" onClick={handleClose} disabled={loading}>
              {cancelLabel}
            </Button>
          )}
          <Button
            variant={meta.btnVariant}
            loading={loading}
            disabled={!inputSatisfied}
            onClick={() => {
              if (onConfirm) {
                void onConfirm();
              } else {
                handleClose();
              }
            }}
          >
            {confirmLabel}
          </Button>
        </>
      }
    >
      <div className="space-y-4 text-sm text-[var(--text-secondary)] leading-relaxed">
        {description && <div>{description}</div>}

        {consequences && consequences.length > 0 && (
          <div className={`rounded-xl border p-3.5 text-xs space-y-1.5 ${meta.bgClass}`}>
            <p className="font-semibold text-[var(--text-primary)]">What happens next:</p>
            <ul className="list-disc pl-4 space-y-1 text-[var(--text-secondary)]">
              {consequences.map((c) => (
                <li key={c}>{c}</li>
              ))}
            </ul>
          </div>
        )}

        {confirmInputExpected && (
          <div className="space-y-1.5">
            <label className="block text-xs font-medium text-[var(--text-primary)]">
              {confirmInputLabel || `Type "${confirmInputExpected}" to confirm`}
            </label>
            <input
              type="text"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              placeholder={confirmInputExpected}
              className="cg-input w-full rounded-lg px-3 py-2 text-xs font-mono"
            />
          </div>
        )}
      </div>
    </Modal>
  );
}
