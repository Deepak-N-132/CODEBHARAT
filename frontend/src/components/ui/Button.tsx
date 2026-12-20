import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from 'react';
import { Loader2 } from 'lucide-react';

export type ButtonVariant =
  | 'primary'
  | 'cyan'
  | 'secondary'
  | 'ghost'
  | 'danger'
  | 'dangerSoft'
  | 'success'
  | 'successSoft'
  | 'warningSoft';

export type ButtonSize = 'xs' | 'sm' | 'md' | 'lg';

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  leftIcon?: ReactNode;
  rightIcon?: ReactNode;
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    'bg-[#0B1220] text-white hover:bg-[#111C32] dark:bg-[#06B6D4] dark:text-[#0B1220] dark:hover:bg-[#22D3EE] shadow-sm border border-transparent',
  cyan:
    'bg-[#06B6D4] text-white hover:bg-[#0891B2] shadow-sm shadow-cyan-500/20 border border-transparent',
  secondary:
    'bg-[var(--bg-card)] text-[var(--text-primary)] border border-[var(--border-default)] hover:border-[var(--border-strong)] hover:bg-[var(--bg-subtle)] shadow-[var(--shadow-xs)]',
  ghost:
    'bg-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-subtle)] border border-transparent',
  danger:
    'bg-[#EF4444] text-white hover:bg-[#DC2626] shadow-sm shadow-red-500/20 border border-transparent',
  dangerSoft:
    'bg-[#EF4444]/10 text-[#DC2626] dark:text-[#F87171] border border-[#EF4444]/25 hover:bg-[#EF4444]/18',
  success:
    'bg-[#16A34A] text-white hover:bg-[#15803D] shadow-sm shadow-green-600/20 border border-transparent',
  successSoft:
    'bg-[#16A34A]/10 text-[#15803D] dark:text-[#4ADE80] border border-[#16A34A]/25 hover:bg-[#16A34A]/18',
  warningSoft:
    'bg-[#F59E0B]/12 text-[#B45309] dark:text-[#FBBF24] border border-[#F59E0B]/30 hover:bg-[#F59E0B]/20',
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  xs: 'h-7 px-2.5 text-[11px] gap-1.5 rounded-lg font-medium',
  sm: 'h-8 px-3 text-xs gap-1.5 rounded-lg font-medium',
  md: 'h-9 px-4 text-xs gap-2 rounded-lg font-semibold',
  lg: 'h-11 px-5 text-sm gap-2 rounded-xl font-semibold',
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  {
    variant = 'secondary',
    size = 'md',
    loading = false,
    leftIcon,
    rightIcon,
    disabled,
    className = '',
    children,
    type = 'button',
    ...props
  },
  ref
) {
  const isDisabled = disabled || loading;
  return (
    <button
      ref={ref}
      type={type}
      disabled={isDisabled}
      className={`inline-flex items-center justify-center whitespace-nowrap cursor-pointer transition-all duration-150 active:scale-[0.98] disabled:opacity-50 disabled:cursor-not-allowed disabled:active:scale-100 ${VARIANT_CLASSES[variant]} ${SIZE_CLASSES[size]} ${className}`}
      {...props}
    >
      {loading ? <Loader2 size={size === 'lg' ? 16 : 14} className="animate-spin shrink-0" /> : leftIcon}
      {children}
      {!loading && rightIcon}
    </button>
  );
});
