import type { CSSProperties } from 'react';

export const CHART_COLORS = {
  cyan: '#06B6D4',
  teal: '#14B8A6',
  navy: '#0B1220',
  slate: '#64748B',
  success: '#16A34A',
  warning: '#F59E0B',
  danger: '#EF4444',
  indigo: '#6366F1',
};

export const chartTooltipStyle: CSSProperties = {
  backgroundColor: 'var(--chart-tooltip-bg)',
  border: '1px solid var(--chart-tooltip-border)',
  borderRadius: '10px',
  color: 'var(--chart-tooltip-text)',
  fontSize: '12px',
  boxShadow: '0 10px 25px -8px rgba(0, 0, 0, 0.35)',
  padding: '8px 12px',
};

export const chartTooltipLabelStyle: CSSProperties = {
  color: '#94A3B8',
  fontWeight: 600,
  marginBottom: '2px',
};

export const chartTooltipItemStyle: CSSProperties = {
  color: '#F8FAFC',
  padding: '1px 0',
};
