import { useState } from 'react';
import { Copy, Check } from 'lucide-react';

export default function CopyButton({ value, label, className = '' }: { value: string; label?: string; className?: string }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      // Clipboard API unavailable in restricted contexts
    }
  };

  return (
    <button
      type="button"
      onClick={() => void handleCopy()}
      title={`Copy ${label || 'value'}`}
      aria-label={`Copy ${label || 'value'}`}
      className={`inline-flex items-center gap-1 px-2 py-1 rounded-md text-[11px] font-medium text-[var(--text-secondary)] hover:text-[#0891B2] dark:hover:text-[#22D3EE] hover:bg-[var(--bg-subtle)] border border-transparent hover:border-[var(--border-default)] transition-colors cursor-pointer ${className}`}
    >
      {copied ? <Check size={12} className="text-[#16A34A]" /> : <Copy size={12} />}
      {label && <span>{copied ? 'Copied' : label}</span>}
    </button>
  );
}
