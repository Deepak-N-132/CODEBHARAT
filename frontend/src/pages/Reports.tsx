import { useCallback, useEffect, useState } from 'react';
import { FileBarChart2, Download, Printer, ShieldCheck, ShieldAlert, AlertTriangle, RefreshCw } from 'lucide-react';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from 'recharts';
import { api, extractErrorMessage } from '../lib/api';
import { useToast } from '../context/ToastContext';
import CopyButton from '../components/CopyButton';
import { Badge, Button, ErrorState, PageHeader, StatCard } from '../components/ui';
import { DashboardSkeleton } from '../components/Skeleton';
import { CHART_COLORS, chartTooltipItemStyle, chartTooltipStyle } from '../components/dashboard/chartTheme';

interface ExecutiveReport {
  report_title: string;
  generated_at: string;
  generated_by: string;
  data_root: string;
  disclaimer: string;
  consent_summary: {
    total_users: number;
    granted_records: number;
    withdrawn_records: number;
    consent_audit_events: number;
  };
  pii_inventory_summary: {
    total_sources: number;
    total_records_scanned: number;
    pii_type_distribution: Array<{ pii_type: string; source_count: number }>;
  };
  erasure_summary: {
    total_requests: number;
    verified: number;
    partial_exceptions: number;
    pending_previewed: number;
  };
  cybersecurity_summary: {
    total_events: number;
    total_incidents: number;
    high_risk: number;
    export_manifests: number;
    contained_actors: number;
    ml_evaluation: {
      precision: number;
      recall: number;
      f1_score: number;
      false_positive_rate: number;
    };
  };
  audit_integrity: {
    valid: boolean;
    algorithm: string;
    total_events: number;
    verified_events: number;
    latest_hash: string | null;
  };
}

export default function Reports() {
  const { toast } = useToast();
  const [report, setReport] = useState<ExecutiveReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadReport = useCallback(async (manual = false) => {
    setLoading(true);
    setError('');
    try {
      const res = await api.get<ExecutiveReport>('/api/reports/executive');
      setReport(res.data);
      if (manual) toast('success', 'Report regenerated', 'Fresh governance snapshot compiled.');
    } catch (err) {
      const msg = extractErrorMessage(err, 'Failed to generate executive report.');
      setError(msg);
      if (manual) toast('error', 'Generation failed', msg);
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    let active = true;
    api
      .get<ExecutiveReport>('/api/reports/executive')
      .then((res) => active && setReport(res.data))
      .catch((err) => active && setError(extractErrorMessage(err, 'Failed to generate executive report.')))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, []);

  const downloadJson = () => {
    if (!report) return;
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `revokemap-executive-report-${report.generated_at.slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(url);
    toast('success', 'JSON exported', 'Executive report downloaded.');
  };

  const downloadHtml = () => {
    if (!report) return;
    const html = `<!doctype html><html><head><meta charset="utf-8"><title>${report.report_title}</title>
<style>body{font-family:Inter,Arial,sans-serif;max-width:860px;margin:40px auto;color:#172033;line-height:1.5;background:#f5f7fb;padding:24px}
.sheet{background:#fff;border:1px solid #e2e8f0;border-radius:16px;padding:32px}
h1{color:#0b1220;margin:0 0 6px}.sub{color:#64748b;font-size:13px;margin:0 0 20px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:20px 0}
.card{border:1px solid #e2e8f0;border-radius:12px;padding:16px;background:#fbfcfe}
.warn{background:#fffbeb;border:1px solid #fde68a;color:#92400e;padding:12px;border-radius:10px;font-size:13px}
code{background:#f1f5f9;padding:2px 6px;border-radius:4px;font-size:12px}</style></head><body><div class="sheet">
<h1>${report.report_title}</h1>
<p class="sub">Generated: ${report.generated_at} by ${report.generated_by} &middot; Data root: <code>${report.data_root}</code></p>
<div class="warn">${report.disclaimer}</div>
<div class="grid">
<div class="card"><h3>Consent Intelligence</h3><p>Users: ${report.consent_summary.total_users}<br>Granted: ${report.consent_summary.granted_records}<br>Withdrawn: ${report.consent_summary.withdrawn_records}<br>Audit events: ${report.consent_summary.consent_audit_events}</p></div>
<div class="card"><h3>PII Inventory</h3><p>Sources: ${report.pii_inventory_summary.total_sources}<br>Records scanned: ${report.pii_inventory_summary.total_records_scanned}</p></div>
<div class="card"><h3>Erasure Workflows</h3><p>Total: ${report.erasure_summary.total_requests}<br>Verified: ${report.erasure_summary.verified}<br>Partial Exceptions: ${report.erasure_summary.partial_exceptions}<br>Pending: ${report.erasure_summary.pending_previewed}</p></div>
<div class="card"><h3>Cybersecurity & ML</h3><p>Events: ${report.cybersecurity_summary.total_events}<br>Incidents: ${report.cybersecurity_summary.total_incidents} (${report.cybersecurity_summary.high_risk} high)<br>Manifests: ${report.cybersecurity_summary.export_manifests}<br>IForest F1: ${(report.cybersecurity_summary.ml_evaluation.f1_score * 100).toFixed(1)}%</p></div>
</div>
<div class="card"><h3>Audit Integrity</h3><p>Status: <strong>${report.audit_integrity.valid ? 'VERIFIED INTACT' : 'TAMPERED'}</strong> (${report.audit_integrity.algorithm})<br>Verified: ${report.audit_integrity.verified_events}/${report.audit_integrity.total_events}<br>Latest hash: <code>${report.audit_integrity.latest_hash || 'none'}</code></p></div>
</div></body></html>`;
    const blob = new Blob([html], { type: 'text/html' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `revokemap-report-${report.generated_at.slice(0, 10)}.html`;
    a.click();
    URL.revokeObjectURL(url);
    toast('success', 'HTML exported', 'Printable report downloaded.');
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Executive Governance Reports"
        description="Cross-module snapshot of consent posture, PII inventory, erasure evidence, ML metrics, and audit integrity."
        actions={
          <>
            <Button variant="secondary" leftIcon={<RefreshCw size={14} />} loading={loading} onClick={() => void loadReport(true)}>
              Regenerate
            </Button>
            <Button variant="secondary" leftIcon={<Printer size={14} />} disabled={!report} onClick={downloadHtml}>
              Export HTML
            </Button>
            <Button variant="cyan" leftIcon={<Download size={14} />} disabled={!report} onClick={downloadJson}>
              Export JSON
            </Button>
          </>
        }
      />

      {error && <ErrorState message={error} onRetry={() => void loadReport(true)} />}

      {loading ? (
        <DashboardSkeleton />
      ) : report ? (
        <>
          <div className="rounded-2xl border border-amber-200 dark:border-amber-500/30 bg-amber-50/80 dark:bg-amber-500/[0.08] p-4 flex items-start gap-3 text-xs text-amber-900 dark:text-amber-200">
            <AlertTriangle size={17} className="shrink-0 mt-0.5 text-[#D97706] dark:text-[#F59E0B]" />
            <span>{report.disclaimer}</span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
            <StatCard label="Granted Consents" value={report.consent_summary.granted_records} description={`${report.consent_summary.withdrawn_records} withdrawn`} icon={<FileBarChart2 size={18} />} accent="cyan" />
            <StatCard label="PII Records Scanned" value={report.pii_inventory_summary.total_records_scanned.toLocaleString()} description={`${report.pii_inventory_summary.total_sources} sources`} icon={<FileBarChart2 size={18} />} accent="teal" />
            <StatCard label="Erasure Requests" value={report.erasure_summary.total_requests} description={`${report.erasure_summary.verified} verified · ${report.erasure_summary.partial_exceptions} exceptions`} icon={<FileBarChart2 size={18} />} accent="navy" />
            <StatCard label="ML F1 Score" value={`${(report.cybersecurity_summary.ml_evaluation.f1_score * 100).toFixed(1)}%`} description={`FPR ${(report.cybersecurity_summary.ml_evaluation.false_positive_rate * 100).toFixed(1)}%`} icon={<FileBarChart2 size={18} />} accent="success" />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="cg-card rounded-2xl p-5">
              <h2 className="text-sm font-bold text-[var(--text-primary)] mb-1">PII Type Distribution</h2>
              <p className="text-xs text-[var(--text-secondary)] mb-4">Source count per detected identifier type</p>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={report.pii_inventory_summary.pii_type_distribution.slice(0, 8)} layout="vertical" margin={{ left: 8, right: 16 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" horizontal={false} />
                    <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11, fill: 'var(--chart-text)' }} axisLine={false} tickLine={false} />
                    <YAxis dataKey="pii_type" type="category" width={120} tick={{ fontSize: 10, fill: 'var(--chart-text)' }} axisLine={false} tickLine={false} />
                    <Tooltip contentStyle={chartTooltipStyle} itemStyle={chartTooltipItemStyle} />
                    <Bar dataKey="source_count" name="Sources" fill={CHART_COLORS.cyan} radius={[0, 6, 6, 0]} maxBarSize={22} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="cg-card rounded-2xl p-5 space-y-4">
              <h2 className="text-sm font-bold text-[var(--text-primary)]">Module Snapshot</h2>
              <div className="grid grid-cols-2 gap-3 text-xs">
                <div className="p-3.5 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-default)] space-y-1">
                  <p className="font-semibold text-[var(--text-primary)]">Consent</p>
                  <p className="text-[var(--text-secondary)]">Users: {report.consent_summary.total_users}</p>
                  <p className="text-[var(--text-secondary)]">Events: {report.consent_summary.consent_audit_events}</p>
                </div>
                <div className="p-3.5 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-default)] space-y-1">
                  <p className="font-semibold text-[var(--text-primary)]">Erasure</p>
                  <p className="text-[var(--text-secondary)]">Verified: {report.erasure_summary.verified}</p>
                  <p className="text-[var(--text-secondary)]">Pending: {report.erasure_summary.pending_previewed}</p>
                </div>
                <div className="p-3.5 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-default)] space-y-1">
                  <p className="font-semibold text-[var(--text-primary)]">Cybersecurity</p>
                  <p className="text-[var(--text-secondary)]">Events: {report.cybersecurity_summary.total_events}</p>
                  <p className="text-[var(--text-secondary)]">Incidents: {report.cybersecurity_summary.total_incidents}</p>
                </div>
                <div className="p-3.5 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-default)] space-y-1">
                  <p className="font-semibold text-[var(--text-primary)]">Response</p>
                  <p className="text-[var(--text-secondary)]">Manifests: {report.cybersecurity_summary.export_manifests}</p>
                  <p className="text-[var(--text-secondary)]">Contained: {report.cybersecurity_summary.contained_actors}</p>
                </div>
              </div>
            </div>
          </div>

          <div
            className={`cg-card rounded-2xl p-5 flex items-start gap-3.5 border ${
              report.audit_integrity.valid
                ? 'border-emerald-200 dark:border-emerald-500/30'
                : 'border-red-300 dark:border-red-500/40'
            }`}
          >
            <div className={`p-2 rounded-xl shrink-0 ${report.audit_integrity.valid ? 'bg-emerald-50 text-[#16A34A] dark:bg-emerald-500/15' : 'bg-red-50 text-[#EF4444] dark:bg-red-500/15'}`}>
              {report.audit_integrity.valid ? <ShieldCheck size={24} /> : <ShieldAlert size={24} />}
            </div>
            <div className="min-w-0 flex-1 text-xs space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-sm font-bold text-[var(--text-primary)]">Audit Integrity Summary</h3>
                <Badge tone={report.audit_integrity.valid ? 'success' : 'danger'} dot>
                  {report.audit_integrity.valid ? 'VERIFIED INTACT' : 'TAMPERED'}
                </Badge>
              </div>
              <p className="text-[var(--text-secondary)]">
                {report.audit_integrity.algorithm} &middot; {report.audit_integrity.verified_events}/
                {report.audit_integrity.total_events} events verified
              </p>
              {report.audit_integrity.latest_hash && (
                <div className="flex items-center gap-1.5 pt-0.5">
                  <span className="font-mono text-[11px] text-[var(--text-muted)] truncate max-w-xl">
                    {report.audit_integrity.latest_hash}
                  </span>
                  <CopyButton value={report.audit_integrity.latest_hash} />
                </div>
              )}
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}
