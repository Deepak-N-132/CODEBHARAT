import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Search,
  Download,
  ShieldCheck,
  ShieldAlert,
  RefreshCw,
  Bug,
  RotateCcw,
  Eye,
  ClipboardList,
  CheckCircle2,
  XCircle,
} from 'lucide-react';
import { api, extractErrorMessage } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import CopyButton from '../components/CopyButton';
import {
  Badge,
  Button,
  ConfirmDialog,
  Drawer,
  EmptyState,
  ErrorState,
  Modal,
  PageHeader,
  StatCard,
  type BadgeTone,
} from '../components/ui';
import { TableSkeleton } from '../components/Skeleton';

interface AuditEvent {
  event_id: string;
  event_type: string;
  occurred_at: string;
  actor_id: string;
  subject_id: string | null;
  purpose: string | null;
  resource: string;
  action: string;
  outcome: string;
  event_hash: string;
  metadata?: Record<string, unknown>;
}

interface VerificationResult {
  valid: boolean;
  algorithm: string;
  total_events: number;
  verified_events: number;
  tampered_events: Array<{ seq: number; event_id: string; reason: string }>;
  latest_hash: string | null;
}

function outcomeTone(outcome: string): BadgeTone {
  if (['SUCCESS', 'ALLOW', 'VERIFIED'].includes(outcome)) return 'success';
  if (['DENY', 'TAMPERED_TEST', 'INCIDENT_TRIGGERED', 'EXPIRED'].includes(outcome)) return 'danger';
  if (['PARTIAL_EXCEPTION', 'PREVIEWED'].includes(outcome)) return 'warning';
  return 'info';
}

export default function AuditLogs() {
  const { user } = useAuth();
  const { toast } = useToast();
  const isAdmin = user?.role === 'admin';

  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [verification, setVerification] = useState<VerificationResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  // Filters
  const [search, setSearch] = useState('');
  const [outcomeFilter, setOutcomeFilter] = useState('ALL');
  const [typeFilter, setTypeFilter] = useState('ALL');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');

  // Drawer & Dialogs
  const [selectedEvent, setSelectedEvent] = useState<AuditEvent | null>(null);
  const [verifyDialogOpen, setVerifyDialogOpen] = useState(false);
  const [verifyResultModal, setVerifyResultModal] = useState<VerificationResult | null>(null);
  const [tamperConfirmOpen, setTamperConfirmOpen] = useState(false);
  const [restoreConfirmOpen, setRestoreConfirmOpen] = useState(false);

  const loadAudit = useCallback(async (manual = false) => {
    if (manual) setLoading(true);
    setError('');
    try {
      const params = new URLSearchParams();
      if (search.trim()) params.set('search', search.trim());
      if (outcomeFilter !== 'ALL') params.set('outcome', outcomeFilter);
      params.set('limit', '250');
      const [evRes, verRes] = await Promise.all([
        api.get<{ events: AuditEvent[] }>(`/api/audit/events?${params.toString()}`),
        api.get<VerificationResult>('/api/audit/verify'),
      ]);
      setEvents(evRes.data.events);
      setVerification(verRes.data);
      if (manual) {
        toast(
          verRes.data.valid ? 'success' : 'error',
          verRes.data.valid ? 'Hash chain verified' : 'Tamper detected',
          `${verRes.data.verified_events}/${verRes.data.total_events} events checked.`
        );
      }
    } catch (err) {
      const msg = extractErrorMessage(err, 'Failed to load audit logs.');
      setError(msg);
      if (manual) toast('error', 'Load failed', msg);
    } finally {
      setLoading(false);
    }
  }, [outcomeFilter, search, toast]);

  useEffect(() => {
    let active = true;
    const params = new URLSearchParams();
    if (search.trim()) params.set('search', search.trim());
    if (outcomeFilter !== 'ALL') params.set('outcome', outcomeFilter);
    params.set('limit', '250');
    Promise.all([
      api.get<{ events: AuditEvent[] }>(`/api/audit/events?${params.toString()}`),
      api.get<VerificationResult>('/api/audit/verify'),
    ])
      .then(([evRes, verRes]) => {
        if (!active) return;
        setEvents(evRes.data.events);
        setVerification(verRes.data);
      })
      .catch((err) => {
        if (!active) return;
        setError(extractErrorMessage(err, 'Failed to load audit logs.'));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [outcomeFilter, search]);

  const eventTypes = useMemo(() => {
    const unique = new Set(events.map((e) => e.event_type));
    return Array.from(unique).sort();
  }, [events]);

  const filteredEvents = useMemo(() => {
    return events.filter((e) => {
      if (typeFilter !== 'ALL' && e.event_type !== typeFilter) return false;
      const day = e.occurred_at.slice(0, 10);
      if (dateFrom && day < dateFrom) return false;
      if (dateTo && day > dateTo) return false;
      return true;
    });
  }, [events, typeFilter, dateFrom, dateTo]);

  const handleConfirmVerify = async () => {
    setBusy(true);
    try {
      const res = await api.get<VerificationResult>('/api/audit/verify');
      setVerification(res.data);
      setVerifyDialogOpen(false);
      setVerifyResultModal(res.data);
    } catch (err) {
      toast('error', 'Verification failed', extractErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handleTamperTest = async () => {
    setBusy(true);
    try {
      const res = await api.post<{ verification: VerificationResult }>('/api/audit/demo-tamper');
      setVerification(res.data.verification);
      setTamperConfirmOpen(false);
      toast('warning', 'Tamper probe executed', 'HMAC hash chain flagged the synthetic mutation.');
      await loadAudit(false);
    } catch (err) {
      toast('error', 'Tamper test failed', extractErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handleRestore = async () => {
    setBusy(true);
    try {
      const res = await api.post<{ verification: VerificationResult }>('/api/audit/demo-restore');
      setVerification(res.data.verification);
      setRestoreConfirmOpen(false);
      toast('success', 'Probe restored', 'Hash chain verified intact again.');
      await loadAudit(false);
    } catch (err) {
      toast('error', 'Restore failed', extractErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const exportCSV = () => {
    const headers = [
      'Event ID',
      'Event Type',
      'Actor',
      'Subject',
      'Purpose',
      'Resource',
      'Action',
      'Outcome',
      'Occurred At',
      'HMAC Hash',
    ];
    const rows = filteredEvents.map((e) => [
      e.event_id,
      e.event_type,
      e.actor_id,
      e.subject_id || '',
      e.purpose || '',
      e.resource,
      e.action,
      e.outcome,
      e.occurred_at,
      e.event_hash,
    ]);
    const csv = [headers, ...rows]
      .map((row) => row.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(','))
      .join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'revokemap-audit-chain.csv';
    a.click();
    URL.revokeObjectURL(url);
    toast('success', 'CSV exported', `${filteredEvents.length} audit row(s) downloaded.`);
  };

  const hasFilters = Boolean(search.trim()) || outcomeFilter !== 'ALL' || typeFilter !== 'ALL' || Boolean(dateFrom) || Boolean(dateTo);

  return (
    <div className="space-y-6">
      <PageHeader
        title="Audit Logs"
        description="Append-only HMAC-SHA256 evidence log with hash-chain verification and tamper detection."
        actions={
          <>
            <Button variant="secondary" leftIcon={<RefreshCw size={14} />} onClick={() => void loadAudit(true)}>
              Refresh
            </Button>
            <Button variant="primary" leftIcon={<ShieldCheck size={14} />} onClick={() => setVerifyDialogOpen(true)}>
              Verify Chain
            </Button>
            <Button variant="cyan" leftIcon={<Download size={14} />} onClick={exportCSV} disabled={filteredEvents.length === 0}>
              Export CSV
            </Button>
          </>
        }
      />

      {error && <ErrorState message={error} onRetry={() => void loadAudit(true)} />}

      {/* Summary Stat Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard
          label="Total Records"
          value={verification?.total_events ?? events.length}
          description="Events stored in audit log"
          icon={<ClipboardList size={18} />}
          accent="navy"
        />
        <StatCard
          label="Verified Events"
          value={verification?.verified_events ?? 0}
          description={verification?.algorithm || 'HMAC-SHA256'}
          icon={<CheckCircle2 size={18} />}
          accent="success"
        />
        <StatCard
          label="Verification Status"
          value={verification ? (verification.valid ? 'INTACT' : 'TAMPERED') : '—'}
          description={
            verification
              ? verification.valid
                ? 'No hash breaks detected'
                : `${verification.tampered_events.length} invalid event(s)`
              : 'Click Verify Chain to check'
          }
          icon={verification?.valid === false ? <ShieldAlert size={18} /> : <ShieldCheck size={18} />}
          accent={verification?.valid === false ? 'danger' : 'teal'}
        />
      </div>

      {/* Prominent Verification Banner */}
      {verification && (
        <div
          className={`cg-card rounded-2xl p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4 border ${
            verification.valid
              ? 'border-emerald-200 bg-emerald-50/70 dark:bg-emerald-500/[0.08] dark:border-emerald-500/30'
              : 'border-red-300 bg-red-50/80 dark:bg-red-500/12 dark:border-red-500/40'
          }`}
        >
          <div className="flex items-start gap-3.5 min-w-0">
            <div
              className={`p-2.5 rounded-xl shrink-0 ${
                verification.valid
                  ? 'bg-emerald-100 text-[#16A34A] dark:bg-emerald-500/20'
                  : 'bg-red-100 text-[#EF4444] dark:bg-red-500/20 animate-pulse'
              }`}
            >
              {verification.valid ? <ShieldCheck size={26} /> : <ShieldAlert size={26} />}
            </div>
            <div className="min-w-0">
              <h2
                className={`text-sm font-bold ${
                  verification.valid ? 'text-emerald-800 dark:text-emerald-300' : 'text-red-800 dark:text-red-300'
                }`}
              >
                {verification.valid
                  ? 'HMAC-SHA256 Hash Chain Verified Intact'
                  : `Tampering Detected (${verification.tampered_events.length} broken link)`}
              </h2>
              <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                {verification.verified_events}/{verification.total_events} events verified &middot;{' '}
                {verification.algorithm}
              </p>
              {verification.latest_hash && (
                <div className="flex items-center gap-1.5 mt-1.5">
                  <span className="font-mono text-[11px] text-[var(--text-muted)] truncate max-w-md">
                    Chain tip: {verification.latest_hash}
                  </span>
                  <CopyButton value={verification.latest_hash} />
                </div>
              )}
              {!verification.valid && verification.tampered_events.length > 0 && (
                <p className="text-xs font-mono text-red-700 dark:text-red-300 mt-1.5">
                  First break: seq #{verification.tampered_events[0].seq} ({verification.tampered_events[0].reason})
                </p>
              )}
            </div>
          </div>

          {isAdmin &&
            (verification.valid ? (
              <Button
                variant="dangerSoft"
                leftIcon={<Bug size={14} />}
                onClick={() => setTamperConfirmOpen(true)}
                className="shrink-0"
              >
                Test Tamper Detection
              </Button>
            ) : (
              <Button
                variant="success"
                leftIcon={<RotateCcw size={14} />}
                onClick={() => setRestoreConfirmOpen(true)}
                className="shrink-0"
              >
                Restore Test Probe
              </Button>
            ))}
        </div>
      )}

      {/* Filter Bar */}
      <div className="cg-card rounded-2xl p-4 space-y-3">
        <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
          <div className="relative md:col-span-4">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--text-muted)]" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search actor, subject, resource, event..."
              aria-label="Search audit events"
              className="cg-input w-full rounded-lg pl-9 pr-3 py-2 text-xs"
            />
          </div>
          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            aria-label="Filter by event type"
            className="cg-input rounded-lg px-3 py-2 text-xs md:col-span-2"
          >
            <option value="ALL">All Event Types</option>
            {eventTypes.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
          <select
            value={outcomeFilter}
            onChange={(e) => setOutcomeFilter(e.target.value)}
            aria-label="Filter by outcome"
            className="cg-input rounded-lg px-3 py-2 text-xs md:col-span-2"
          >
            <option value="ALL">All Outcomes</option>
            <option value="SUCCESS">SUCCESS</option>
            <option value="ALLOW">ALLOW</option>
            <option value="DENY">DENY</option>
            <option value="INCIDENT_TRIGGERED">INCIDENT_TRIGGERED</option>
            <option value="PARTIAL_EXCEPTION">PARTIAL_EXCEPTION</option>
          </select>
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => setDateFrom(e.target.value)}
            aria-label="From date"
            className="cg-input rounded-lg px-3 py-2 text-xs md:col-span-2"
          />
          <input
            type="date"
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            aria-label="To date"
            className="cg-input rounded-lg px-3 py-2 text-xs md:col-span-2"
          />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] font-medium text-[var(--text-muted)] mr-1">Quick range:</span>
            <button
              type="button"
              onClick={() => {
                setDateFrom('');
                setDateTo('');
              }}
              className={`px-2.5 py-1 rounded-full text-[11px] font-semibold border transition-colors cursor-pointer ${
                !dateFrom && !dateTo
                  ? 'bg-[#0B1220] text-white border-[#0B1220] dark:bg-[#06B6D4] dark:text-[#0B1220] dark:border-[#06B6D4]'
                  : 'bg-[var(--bg-subtle)] text-[var(--text-secondary)] border-[var(--border-default)] hover:text-[var(--text-primary)]'
              }`}
            >
              All Dates
            </button>
            <button
              type="button"
              onClick={() => {
                const today = new Date().toISOString().slice(0, 10);
                setDateFrom(today);
                setDateTo(today);
              }}
              className="px-2.5 py-1 rounded-full text-[11px] font-semibold border bg-[var(--bg-subtle)] text-[var(--text-secondary)] border-[var(--border-default)] hover:border-[#06B6D4] hover:text-[var(--text-primary)] transition-colors cursor-pointer"
            >
              Today
            </button>
            <button
              type="button"
              onClick={() => {
                const now = new Date();
                const weekAgo = new Date(now.getTime() - 6 * 24 * 60 * 60 * 1000);
                setDateFrom(weekAgo.toISOString().slice(0, 10));
                setDateTo(now.toISOString().slice(0, 10));
              }}
              className="px-2.5 py-1 rounded-full text-[11px] font-semibold border bg-[var(--bg-subtle)] text-[var(--text-secondary)] border-[var(--border-default)] hover:border-[#06B6D4] hover:text-[var(--text-primary)] transition-colors cursor-pointer"
            >
              Last 7 Days
            </button>
          </div>
          {hasFilters && (
            <Button
              variant="ghost"
              size="xs"
              leftIcon={<RotateCcw size={12} />}
              onClick={() => {
                setSearch('');
                setOutcomeFilter('ALL');
                setTypeFilter('ALL');
                setDateFrom('');
                setDateTo('');
              }}
            >
              Clear filters
            </Button>
          )}
        </div>
      </div>

      {/* Audit Table */}
      <div className="cg-card rounded-2xl overflow-hidden">
        <div className="px-5 py-4 border-b border-[var(--border-subtle)] flex items-center justify-between">
          <h2 className="text-sm font-bold text-[var(--text-primary)]">
            Audit Events ({filteredEvents.length})
          </h2>
        </div>

        {loading ? (
          <TableSkeleton rows={6} />
        ) : filteredEvents.length === 0 ? (
          <EmptyState
            title="No matching audit events"
            description="Adjust your search, event type, outcome, or date filters."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[var(--bg-subtle)] text-[var(--text-secondary)] uppercase tracking-wider text-[11px] border-b border-[var(--border-default)]">
                <tr>
                  <th className="px-4 py-3 font-semibold">Event ID</th>
                  <th className="px-4 py-3 font-semibold">Event Type</th>
                  <th className="px-4 py-3 font-semibold">Actor</th>
                  <th className="px-4 py-3 font-semibold">Related Entity</th>
                  <th className="px-4 py-3 font-semibold">Timestamp (UTC)</th>
                  <th className="px-4 py-3 font-semibold">Outcome</th>
                  <th className="px-4 py-3 font-semibold text-right">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {filteredEvents.map((ev) => (
                  <tr
                    key={ev.event_id}
                    onClick={() => setSelectedEvent(ev)}
                    className="hover:bg-[var(--bg-subtle)]/60 transition-colors cursor-pointer"
                  >
                    <td className="px-4 py-3 font-mono text-[11px] text-[var(--text-secondary)] whitespace-nowrap">
                      {ev.event_id.slice(0, 8)}…
                    </td>
                    <td className="px-4 py-3 font-mono font-semibold text-[var(--text-primary)] whitespace-nowrap">
                      {ev.event_type}
                    </td>
                    <td className="px-4 py-3 text-[var(--text-secondary)]">{ev.actor_id}</td>
                    <td className="px-4 py-3 font-mono text-[11px] text-[#0891B2] dark:text-[#22D3EE] whitespace-nowrap">
                      {ev.subject_id || ev.resource}
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px] text-[var(--text-secondary)] whitespace-nowrap">
                      {ev.occurred_at.replace('T', ' ').slice(0, 19)}
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={outcomeTone(ev.outcome)} size="xs">
                        {ev.outcome}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-right" onClick={(e) => e.stopPropagation()}>
                      <Button size="xs" variant="ghost" leftIcon={<Eye size={12} />} onClick={() => setSelectedEvent(ev)}>
                        Inspect
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Event Detail Drawer */}
      <Drawer
        open={Boolean(selectedEvent)}
        onClose={() => setSelectedEvent(null)}
        title={selectedEvent?.event_type || 'Audit Event'}
        subtitle={selectedEvent ? `${selectedEvent.occurred_at.replace('T', ' ').slice(0, 19)} UTC` : undefined}
        badge={selectedEvent ? <Badge tone={outcomeTone(selectedEvent.outcome)}>{selectedEvent.outcome}</Badge> : null}
      >
        {selectedEvent && (
          <div className="space-y-4 text-xs">
            <div className="grid grid-cols-2 gap-3">
              {[
                { label: 'Event ID', value: selectedEvent.event_id, mono: true },
                { label: 'Actor', value: selectedEvent.actor_id, mono: true },
                { label: 'Subject ID', value: selectedEvent.subject_id || '—', mono: true },
                { label: 'Purpose', value: selectedEvent.purpose || '—', mono: true },
                { label: 'Action', value: selectedEvent.action, mono: true },
                { label: 'Resource', value: selectedEvent.resource, mono: true },
              ].map((item) => (
                <div key={item.label} className="p-3 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-default)]">
                  <p className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] font-semibold">{item.label}</p>
                  <p className={`mt-1 text-[var(--text-primary)] break-all ${item.mono ? 'font-mono text-[11px]' : ''}`}>
                    {item.value}
                  </p>
                </div>
              ))}
            </div>

            <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-subtle)] p-3.5">
              <div className="flex items-center justify-between mb-1">
                <span className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] font-semibold">
                  HMAC-SHA256 Event Hash
                </span>
                <CopyButton value={selectedEvent.event_hash} label="Copy" />
              </div>
              <p className="font-mono text-[11px] text-[var(--text-primary)] break-all">
                {selectedEvent.event_hash}
              </p>
            </div>

            {selectedEvent.metadata && Object.keys(selectedEvent.metadata).length > 0 && (
              <div>
                <p className="text-xs font-bold text-[var(--text-primary)] mb-2">Metadata</p>
                <pre className="rounded-xl bg-[#0B1220] text-slate-100 p-4 text-[11px] font-mono overflow-x-auto leading-relaxed">
                  {JSON.stringify(selectedEvent.metadata, null, 2)}
                </pre>
              </div>
            )}
          </div>
        )}
      </Drawer>

      {/* Verify Chain Confirmation Dialog */}
      <ConfirmDialog
        open={verifyDialogOpen}
        onClose={() => setVerifyDialogOpen(false)}
        onConfirm={handleConfirmVerify}
        variant="confirm"
        title="Verify HMAC-SHA256 Audit Chain"
        description="The backend will recompute every chained event hash in sequence to verify no audit record was modified, inserted, or deleted."
        consequences={[
          'Checks cryptographic integrity against the backend HMAC signing key.',
          'Returns exact verified count and any detected chain breaks.',
        ]}
        confirmLabel="Run Verification"
        loading={busy}
      />

      {/* Verification Result Dialog */}
      <Modal
        open={Boolean(verifyResultModal)}
        onClose={() => setVerifyResultModal(null)}
        size="sm"
        title={verifyResultModal?.valid ? 'Audit Chain Verified' : 'Integrity Check Failed'}
        icon={
          verifyResultModal?.valid ? (
            <div className="p-2 rounded-xl bg-emerald-50 border border-emerald-200 text-[#16A34A] dark:bg-emerald-500/15">
              <CheckCircle2 size={20} />
            </div>
          ) : (
            <div className="p-2 rounded-xl bg-red-50 border border-red-200 text-[#EF4444] dark:bg-red-500/15">
              <XCircle size={20} />
            </div>
          )
        }
        footer={
          <Button variant="primary" onClick={() => setVerifyResultModal(null)}>
            Done
          </Button>
        }
      >
        {verifyResultModal && (
          <div className="space-y-3 text-xs">
            <p className="text-[var(--text-secondary)] leading-relaxed">
              {verifyResultModal.valid
                ? `Backend confirmed all ${verifyResultModal.verified_events} of ${verifyResultModal.total_events} events match the ${verifyResultModal.algorithm} chain.`
                : `Backend detected ${verifyResultModal.tampered_events.length} invalid event(s) in the chain.`}
            </p>
            {verifyResultModal.latest_hash && (
              <div className="rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-default)] p-3">
                <p className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] font-semibold mb-1">Latest Chain Tip</p>
                <p className="font-mono text-[11px] break-all text-[var(--text-primary)]">{verifyResultModal.latest_hash}</p>
              </div>
            )}
          </div>
        )}
      </Modal>

      {/* Tamper & Restore Confirmation Dialogs (Admin Demo) */}
      <ConfirmDialog
        open={tamperConfirmOpen}
        onClose={() => setTamperConfirmOpen(false)}
        onConfirm={handleTamperTest}
        variant="warning"
        title="Run Synthetic Tamper Probe?"
        description="This admin demo mutates a synthetic probe record so you can verify that HMAC-SHA256 verification catches unauthorized edits immediately."
        confirmLabel="Run Tamper Probe"
        loading={busy}
      />

      <ConfirmDialog
        open={restoreConfirmOpen}
        onClose={() => setRestoreConfirmOpen(false)}
        onConfirm={handleRestore}
        variant="success"
        title="Restore Synthetic Test Probe?"
        description="Reverts the synthetic tamper probe and re-verifies that the entire audit chain is intact."
        confirmLabel="Restore & Verify"
        loading={busy}
      />
    </div>
  );
}
