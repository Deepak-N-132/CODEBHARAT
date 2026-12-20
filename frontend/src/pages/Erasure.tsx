import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Search,
  Database,
  FileCheck,
  Trash2,
  Award,
  Download,
  AlertTriangle,
  Play,
  Plus,
  RefreshCw,
  CheckCircle2,
  Clock,
  Eye,
  RotateCcw,
  ShieldAlert,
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

interface PreviewLocation {
  location: string;
  record_type: string;
  records_found: number;
  retention_decision: string;
}

interface LocationResult {
  location: string;
  status: string;
  records_affected?: number;
  detail?: string;
}

interface ErasureRequestItem {
  request_id: string;
  user_id: string;
  status: string;
  requested_at: string;
  reason?: string;
  preview: {
    locations: PreviewLocation[];
    warnings?: string[];
  } | null;
  per_location_results: LocationResult[] | null;
  verification: {
    status: string;
    honesty_statement?: string;
  } | null;
}

interface ErasureCertificate {
  certificate_id: string;
  request_id: string;
  subject_id: string;
  status: string;
  issued_at: string;
  honesty_statement: string;
  signature_algo: string;
  signature: string;
  erased_or_anonymized: Array<{ location: string; status: string }>;
  retention_exceptions: Array<{ location: string; status: string }>;
}

function statusTone(st: string): BadgeTone {
  if (st === 'VERIFIED' || st === 'ERASED' || st === 'ANONYMIZED') return 'success';
  if (st === 'PARTIAL_EXCEPTION' || st.startsWith('EXCEPTION_') || st === 'RETAINED_PSEUDONYMIZED') return 'warning';
  if (st === 'PREVIEWED') return 'info';
  if (st === 'REVIEW_REQUIRED' || st === 'EXECUTION_BLOCKED') return 'danger';
  return 'neutral';
}

const WORKFLOW_STAGES = [
  'Request Created',
  'Identity Resolution',
  'Data Discovery',
  'Retention Review',
  'Authorization Review',
  'Verification',
];

function computeStageStatus(req: ErasureRequestItem, index: number): 'done' | 'current' | 'warning' | 'pending' {
  const isCompleted = ['VERIFIED', 'PARTIAL_EXCEPTION'].includes(req.status);
  const isPreviewed = req.status === 'PREVIEWED';
  const isBlocked = ['REVIEW_REQUIRED', 'EXECUTION_BLOCKED'].includes(req.status);
  const hasPreview = Boolean(req.preview?.locations);

  if (index === 0) return 'done';
  if (index === 1) return req.user_id ? 'done' : 'current';
  if (index === 2) return hasPreview ? 'done' : isPreviewed ? 'done' : 'current';
  if (index === 3) return hasPreview ? 'done' : 'pending';
  if (index === 4) {
    if (isCompleted) return 'done';
    if (isBlocked) return 'warning';
    if (isPreviewed) return 'current';
    return 'pending';
  }
  // Verification stage
  if (req.status === 'VERIFIED') return 'done';
  if (req.status === 'PARTIAL_EXCEPTION') return 'warning';
  return 'pending';
}

export default function Erasure() {
  const { user } = useAuth();
  const { toast } = useToast();
  const canExecute = user?.role === 'admin' || user?.role === 'operator';

  const [requests, setRequests] = useState<ErasureRequestItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Filters
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');

  // Create modal
  const [createModalOpen, setCreateModalOpen] = useState(false);
  const [idType, setIdType] = useState<'user_id' | 'email' | 'phone'>('user_id');
  const [idValue, setIdValue] = useState(user?.subject_id || '');
  const [reason, setReason] = useState('Customer right-to-erasure request');
  const [formError, setFormError] = useState('');
  const [busy, setBusy] = useState(false);

  // Drawer & Dialogs
  const [selected, setSelected] = useState<ErasureRequestItem | null>(null);
  const [executeTarget, setExecuteTarget] = useState<ErasureRequestItem | null>(null);
  const [certificate, setCertificate] = useState<ErasureCertificate | null>(null);
  const [loadingCert, setLoadingCert] = useState(false);

  const loadRequests = useCallback(async (manual = false) => {
    if (manual) setLoading(true);
    setError('');
    try {
      const res = await api.get<{ requests: ErasureRequestItem[] }>('/api/erasure/requests');
      setRequests(res.data.requests);
      setSelected((prev) =>
        prev ? res.data.requests.find((r) => r.request_id === prev.request_id) || null : null
      );
      if (manual) toast('success', 'Requests refreshed', `Loaded ${res.data.requests.length} erasure request(s).`);
    } catch (err) {
      const msg = extractErrorMessage(err, 'Failed to load erasure requests.');
      setError(msg);
      if (manual) toast('error', 'Load failed', msg);
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    let active = true;
    api
      .get<{ requests: ErasureRequestItem[] }>('/api/erasure/requests')
      .then((res) => {
        if (!active) return;
        setRequests(res.data.requests);
      })
      .catch((err) => {
        if (!active) return;
        setError(extractErrorMessage(err, 'Failed to load erasure requests.'));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const stats = useMemo(() => {
    return {
      total: requests.length,
      verified: requests.filter((r) => r.status === 'VERIFIED').length,
      partial: requests.filter((r) => r.status === 'PARTIAL_EXCEPTION').length,
      pending: requests.filter((r) => ['REQUESTED', 'PREVIEWED'].includes(r.status)).length,
    };
  }, [requests]);

  const filteredRequests = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return requests.filter((r) => {
      if (statusFilter !== 'ALL' && r.status !== statusFilter) return false;
      if (q && !r.request_id.toLowerCase().includes(q) && !r.user_id.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [requests, searchQuery, statusFilter]);

  const handleCreateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const val = idValue.trim();
    if (!val) {
      setFormError(`Please enter a valid ${idType.replace('_', ' ')}.`);
      return;
    }
    if (idType === 'email' && !val.includes('@')) {
      setFormError('Please enter a valid email address.');
      return;
    }
    setBusy(true);
    setFormError('');
    const payload: Record<string, string> = { reason: reason.trim() || 'Right-to-erasure request' };
    payload[idType] = val;

    try {
      const res = await api.post<ErasureRequestItem>('/api/erasure/requests', payload);
      setCreateModalOpen(false);
      setSelected(res.data);
      toast(
        'success',
        'Erasure preview created',
        `Mapped ${res.data.preview?.locations.length || 0} data source(s) for ${res.data.user_id}.`
      );
      await loadRequests(false);
    } catch (err) {
      const msg = extractErrorMessage(err, 'Failed to create erasure request.');
      setFormError(msg);
      toast('error', 'Request failed', msg);
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmExecute = async () => {
    if (!executeTarget) return;
    setBusy(true);
    try {
      const res = await api.post<ErasureRequestItem>(`/api/erasure/requests/${executeTarget.request_id}/execute`);
      setSelected(res.data);
      setExecuteTarget(null);
      toast(
        res.data.status === 'VERIFIED' ? 'success' : 'warning',
        `Execution finished (${res.data.status})`,
        `Executed approved policy on disposable test_seed_app.`
      );
      await loadRequests(false);
    } catch (err) {
      toast('error', 'Execution failed', extractErrorMessage(err, 'Failed to execute erasure policy.'));
    } finally {
      setBusy(false);
    }
  };

  const handleViewCertificate = async (reqId: string) => {
    setLoadingCert(true);
    try {
      const res = await api.get<ErasureCertificate>(`/api/erasure/requests/${reqId}/certificate`);
      setCertificate(res.data);
    } catch (err) {
      toast(
        'error',
        'Certificate unavailable',
        extractErrorMessage(err, 'Certificates require completed execution and verification.')
      );
    } finally {
      setLoadingCert(false);
    }
  };

  const downloadCertJson = () => {
    if (!certificate) return;
    const blob = new Blob([JSON.stringify(certificate, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${certificate.certificate_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
    toast('success', 'Certificate downloaded', `${certificate.certificate_id}.json saved.`);
  };

  const hasFilters = Boolean(searchQuery.trim()) || statusFilter !== 'ALL';

  return (
    <div className="space-y-6">
      <PageHeader
        title="Data Erasure & Retention"
        description="Discover personal data, review erasure requests and verify available evidence."
        actions={
          <>
            <Button
              variant="secondary"
              leftIcon={<RefreshCw size={14} />}
              onClick={() => void loadRequests(true)}
            >
              Refresh
            </Button>
            <Button
              variant="cyan"
              leftIcon={<Plus size={15} />}
              onClick={() => {
                setFormError('');
                setCreateModalOpen(true);
              }}
            >
              New Erasure Request
            </Button>
          </>
        }
      />

      {/* Safety Boundary Banner */}
      <div className="rounded-2xl border border-amber-200 dark:border-amber-500/30 bg-amber-50/80 dark:bg-amber-500/[0.08] p-4 flex items-start gap-3 text-xs text-amber-900 dark:text-amber-200">
        <AlertTriangle size={18} className="shrink-0 mt-0.5 text-[#D97706] dark:text-[#F59E0B]" />
        <div className="space-y-0.5 leading-relaxed">
          <p className="font-semibold">Honest Status Receipt &amp; Sandbox Boundary</p>
          <p className="opacity-90">
            Requests start in safe preview/review mode. Approved actions target only synthetic{' '}
            <code className="font-mono font-semibold">test_seed_app</code>; original{' '}
            <code className="font-mono font-semibold">seed_app</code> is untouched. Unknown destinations, immutable
            backups, statutory orders, and append-only logs are surfaced explicitly as pending or retained-with-reason
            &mdash; never silently marked deleted.
          </p>
        </div>
      </div>

      {error && <ErrorState message={error} onRetry={() => void loadRequests(true)} />}

      {/* KPI Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Total Requests"
          value={stats.total}
          description="All tracked erasure requests"
          icon={<Database size={18} />}
          accent="navy"
          active={statusFilter === 'ALL'}
          onClick={() => setStatusFilter('ALL')}
        />
        <StatCard
          label="Pending / Previewed"
          value={stats.pending}
          description="Awaiting review or execution"
          icon={<Clock size={18} />}
          accent="cyan"
          active={statusFilter === 'PREVIEWED'}
          onClick={() => setStatusFilter((s) => (s === 'PREVIEWED' ? 'ALL' : 'PREVIEWED'))}
        />
        <StatCard
          label="Partial Exceptions"
          value={stats.partial}
          description="Retained per legal/immutable policy"
          icon={<ShieldAlert size={18} />}
          accent="warning"
          active={statusFilter === 'PARTIAL_EXCEPTION'}
          onClick={() => setStatusFilter((s) => (s === 'PARTIAL_EXCEPTION' ? 'ALL' : 'PARTIAL_EXCEPTION'))}
        />
        <StatCard
          label="Fully Verified"
          value={stats.verified}
          description="Completed with signed evidence"
          icon={<CheckCircle2 size={18} />}
          accent="success"
          active={statusFilter === 'VERIFIED'}
          onClick={() => setStatusFilter((s) => (s === 'VERIFIED' ? 'ALL' : 'VERIFIED'))}
        />
      </div>

      {/* Filter Bar */}
      <div className="cg-card rounded-2xl p-4 flex flex-col sm:flex-row sm:items-center gap-3">
        <div className="relative flex-1">
          <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--text-muted)]" />
          <input
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search by Request ID or Subject ID..."
            aria-label="Search erasure requests"
            className="cg-input w-full rounded-lg pl-9 pr-3 py-2 text-xs font-mono"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label="Filter by request status"
          className="cg-input rounded-lg px-3 py-2 text-xs"
        >
          <option value="ALL">All Statuses</option>
          <option value="REQUESTED">REQUESTED</option>
          <option value="PREVIEWED">PREVIEWED</option>
          <option value="PARTIAL_EXCEPTION">PARTIAL_EXCEPTION</option>
          <option value="VERIFIED">VERIFIED</option>
          <option value="REVIEW_REQUIRED">REVIEW_REQUIRED</option>
        </select>
        {hasFilters && (
          <Button
            variant="ghost"
            size="sm"
            leftIcon={<RotateCcw size={13} />}
            onClick={() => {
              setSearchQuery('');
              setStatusFilter('ALL');
            }}
          >
            Clear filters
          </Button>
        )}
      </div>

      {/* Request Tracking Table */}
      <div className="cg-card rounded-2xl overflow-hidden">
        <div className="px-5 py-4 border-b border-[var(--border-subtle)] flex items-center justify-between">
          <h2 className="text-sm font-bold text-[var(--text-primary)]">
            Erasure Request Queue ({filteredRequests.length})
          </h2>
        </div>

        {loading ? (
          <TableSkeleton rows={4} />
        ) : filteredRequests.length === 0 ? (
          <EmptyState
            icon={<Trash2 size={22} />}
            title={hasFilters ? 'No matching requests' : 'No erasure requests submitted yet'}
            description={
              hasFilters
                ? 'Try clearing your search or status filter.'
                : 'Create a request to resolve identity, discover PII locations, and inspect retention decisions.'
            }
            action={
              <Button variant="cyan" size="sm" leftIcon={<Plus size={14} />} onClick={() => setCreateModalOpen(true)}>
                Create Erasure Request
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[var(--bg-subtle)] text-[var(--text-secondary)] uppercase tracking-wider text-[11px] border-b border-[var(--border-default)]">
                <tr>
                  <th className="px-4 py-3 font-semibold">Request ID</th>
                  <th className="px-4 py-3 font-semibold">User ID</th>
                  <th className="px-4 py-3 font-semibold">Discovered Sources</th>
                  <th className="px-4 py-3 font-semibold">Progress</th>
                  <th className="px-4 py-3 font-semibold">Created Date</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {filteredRequests.map((r) => (
                  <tr
                    key={r.request_id}
                    onClick={() => setSelected(r)}
                    className="hover:bg-[var(--bg-subtle)]/60 transition-colors cursor-pointer"
                  >
                    <td className="px-4 py-3.5 font-mono text-[var(--text-primary)] whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                      <div className="inline-flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => setSelected(r)}
                          className="hover:text-[#06B6D4] font-semibold cursor-pointer"
                        >
                          {r.request_id.slice(0, 8)}…
                        </button>
                        <CopyButton value={r.request_id} />
                      </div>
                    </td>
                    <td className="px-4 py-3.5 font-mono font-semibold text-[#0891B2] dark:text-[#22D3EE]">
                      {r.user_id}
                    </td>
                    <td className="px-4 py-3.5 text-[var(--text-secondary)] tabular-nums">
                      {r.preview?.locations.length || 0} location(s)
                    </td>
                    <td className="px-4 py-3.5 min-w-[130px]">
                      {(() => {
                        const completed = WORKFLOW_STAGES.filter((_, idx) => computeStageStatus(r, idx) === 'done').length;
                        const hasWarning = WORKFLOW_STAGES.some((_, idx) => computeStageStatus(r, idx) === 'warning');
                        const pct = Math.round((completed / WORKFLOW_STAGES.length) * 100);
                        return (
                          <div className="space-y-1">
                            <div className="flex items-center justify-between text-[10px] font-mono text-[var(--text-muted)]">
                              <span>{completed}/{WORKFLOW_STAGES.length}</span>
                              <span>{pct}%</span>
                            </div>
                            <div className="h-1.5 w-full rounded-full bg-[var(--bg-subtle)] overflow-hidden">
                              <div
                                className={`h-full rounded-full transition-all duration-300 ${
                                  hasWarning ? 'bg-[#F59E0B]' : pct === 100 ? 'bg-[#16A34A]' : 'bg-[#06B6D4]'
                                }`}
                                style={{ width: `${pct}%` }}
                              />
                            </div>
                          </div>
                        );
                      })()}
                    </td>
                    <td className="px-4 py-3.5 font-mono text-[11px] text-[var(--text-secondary)] whitespace-nowrap">
                      {r.requested_at.slice(0, 19).replace('T', ' ')} UTC
                    </td>
                    <td className="px-4 py-3.5">
                      <Badge tone={statusTone(r.status)} dot>
                        {r.status}
                      </Badge>
                    </td>
                    <td className="px-4 py-3.5" onClick={(e) => e.stopPropagation()}>
                      <div className="flex items-center justify-end gap-1.5">
                        <Button size="xs" variant="ghost" leftIcon={<Eye size={13} />} onClick={() => setSelected(r)}>
                          Preview
                        </Button>
                        {canExecute && !['VERIFIED', 'PARTIAL_EXCEPTION'].includes(r.status) && (
                          <Button
                            size="xs"
                            variant="dangerSoft"
                            leftIcon={<Play size={12} />}
                            onClick={() => setExecuteTarget(r)}
                          >
                            Execute
                          </Button>
                        )}
                        {r.verification && (
                          <Button
                            size="xs"
                            variant="successSoft"
                            leftIcon={<Award size={12} />}
                            loading={loadingCert}
                            onClick={() => void handleViewCertificate(r.request_id)}
                          >
                            Evidence
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Create Erasure Request Modal */}
      <Modal
        open={createModalOpen}
        onClose={() => !busy && setCreateModalOpen(false)}
        closeOnOverlayClick={!busy}
        title="Create Erasure Preview Request"
        subtitle="Resolve an identity and discover all matching personal data locations without deleting anything."
        icon={
          <div className="p-2 rounded-xl bg-cyan-50 border border-cyan-200 text-[#0891B2] dark:bg-cyan-500/15 dark:border-cyan-500/30">
            <Search size={19} />
          </div>
        }
        footer={
          <>
            <Button variant="secondary" disabled={busy} onClick={() => setCreateModalOpen(false)}>
              Cancel
            </Button>
            <Button variant="cyan" loading={busy} type="submit" form="create-erasure-form" leftIcon={<Search size={14} />}>
              Create &amp; Preview
            </Button>
          </>
        }
      >
        <form id="create-erasure-form" onSubmit={handleCreateSubmit} className="space-y-4">
          <div>
            <p className="text-xs font-semibold text-[var(--text-primary)] mb-2">Identity Lookup Field</p>
            <div className="grid grid-cols-3 gap-2">
              {(['user_id', 'email', 'phone'] as const).map((field) => (
                <button
                  key={field}
                  type="button"
                  disabled={user?.role === 'customer' && field !== 'user_id'}
                  onClick={() => {
                    setIdType(field);
                    setFormError('');
                  }}
                  className={`py-2 px-3 rounded-lg border text-xs font-semibold transition-colors cursor-pointer disabled:opacity-45 ${
                    idType === field
                      ? 'bg-[#0B1220] text-white border-[#0B1220] dark:bg-[#06B6D4] dark:text-[#0B1220] dark:border-[#06B6D4]'
                      : 'bg-[var(--bg-subtle)] text-[var(--text-secondary)] border-[var(--border-default)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  {field === 'user_id' ? 'User ID' : field === 'email' ? 'Email' : 'Phone'}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label htmlFor="erasure-id-value" className="block text-xs font-semibold text-[var(--text-primary)] mb-1">
              {idType === 'user_id' ? 'User ID' : idType === 'email' ? 'Email Address' : 'Phone Number'}
            </label>
            <input
              id="erasure-id-value"
              value={idValue}
              onChange={(e) => setIdValue(e.target.value)}
              disabled={user?.role === 'customer'}
              placeholder={
                idType === 'user_id' ? 'Enter dataset user ID' : idType === 'email' ? 'Enter email from dataset' : 'Enter phone from dataset'
              }
              className="cg-input w-full rounded-lg px-3.5 py-2.5 text-xs font-mono"
            />
          </div>

          <div>
            <label htmlFor="erasure-reason" className="block text-xs font-semibold text-[var(--text-primary)] mb-1">
              Request Reason
            </label>
            <textarea
              id="erasure-reason"
              rows={2}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="cg-input w-full rounded-lg px-3.5 py-2 text-xs resize-none"
            />
          </div>

          {formError && (
            <p role="alert" className="text-xs font-medium text-[#EF4444]">
              {formError}
            </p>
          )}
        </form>
      </Modal>

      {/* Preview & Workflow Timeline Side Drawer */}
      <Drawer
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
        size="xl"
        title={selected ? `Request ${selected.request_id.slice(0, 12)}` : 'Erasure Preview'}
        subtitle={selected ? `Matched Subject: ${selected.user_id}` : undefined}
        badge={
          selected ? (
            <Badge tone={statusTone(selected.status)} dot>
              {selected.status}
            </Badge>
          ) : null
        }
        footer={
          selected ? (
            <>
              <Button variant="secondary" onClick={() => setSelected(null)}>
                Close
              </Button>
              {selected.verification && (
                <Button
                  variant="success"
                  leftIcon={<Award size={14} />}
                  loading={loadingCert}
                  onClick={() => void handleViewCertificate(selected.request_id)}
                >
                  View Certificate
                </Button>
              )}
              {canExecute && !['VERIFIED', 'PARTIAL_EXCEPTION'].includes(selected.status) && (
                <Button
                  variant="danger"
                  leftIcon={<Play size={14} />}
                  onClick={() => setExecuteTarget(selected)}
                >
                  Execute Approved Policy
                </Button>
              )}
            </>
          ) : null
        }
      >
        {selected && (
          <>
            {/* 6-Stage Erasure Workflow Timeline */}
            <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-subtle)]/60 p-4">
              <p className="text-xs font-bold text-[var(--text-primary)] mb-3">Erasure Workflow Timeline</p>
              <ol className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                {WORKFLOW_STAGES.map((stage, idx) => {
                  const st = computeStageStatus(selected, idx);
                  return (
                    <li
                      key={stage}
                      className={`rounded-lg border p-2.5 text-[11px] flex items-center gap-2 ${
                        st === 'done'
                          ? 'bg-emerald-50/80 border-emerald-200 text-emerald-800 dark:bg-emerald-500/12 dark:border-emerald-500/30 dark:text-emerald-300'
                          : st === 'warning'
                          ? 'bg-amber-50/80 border-amber-200 text-amber-800 dark:bg-amber-500/12 dark:border-amber-500/30 dark:text-amber-300'
                          : st === 'current'
                          ? 'bg-cyan-50/80 border-cyan-300 text-cyan-800 dark:bg-cyan-500/12 dark:border-cyan-500/35 dark:text-cyan-300'
                          : 'bg-[var(--bg-card)] border-[var(--border-default)] text-[var(--text-muted)]'
                      }`}
                    >
                      <span className="h-5 w-5 rounded-full flex items-center justify-center text-[10px] font-bold bg-black/5 dark:bg-white/10 shrink-0">
                        {st === 'done' ? <CheckCircle2 size={12} /> : idx + 1}
                      </span>
                      <span className="font-semibold leading-tight">{stage}</span>
                    </li>
                  );
                })}
              </ol>
            </div>

            {selected.verification?.honesty_statement && (
              <div className="rounded-xl border border-cyan-200 dark:border-cyan-500/30 bg-cyan-50/70 dark:bg-cyan-500/10 p-3.5 flex items-start gap-2.5 text-xs text-cyan-900 dark:text-cyan-200">
                <FileCheck size={16} className="shrink-0 mt-0.5 text-[#0891B2] dark:text-[#22D3EE]" />
                <span className="leading-relaxed">{selected.verification.honesty_statement}</span>
              </div>
            )}

            {selected.preview?.warnings && selected.preview.warnings.length > 0 && (
              <div className="rounded-xl border border-amber-200 bg-amber-50/80 dark:bg-amber-500/10 dark:border-amber-500/30 p-3.5 text-xs space-y-1 text-amber-900 dark:text-amber-200">
                <p className="font-semibold">Warnings &amp; Review Notes</p>
                {selected.preview.warnings.map((w, i) => (
                  <p key={i}>&bull; {w}</p>
                ))}
              </div>
            )}

            <div>
              <div className="flex items-center justify-between mb-2.5">
                <p className="text-xs font-bold text-[var(--text-primary)]">
                  Discovered Data Locations ({(selected.per_location_results || selected.preview?.locations || []).length})
                </p>
                <span className="text-[11px] text-[var(--text-secondary)]">
                  {selected.per_location_results ? 'Execution results' : 'Preview retention decisions'}
                </span>
              </div>

              <div className="space-y-2">
                {(selected.per_location_results || selected.preview?.locations || []).map((loc, idx) => {
                  const decision = 'status' in loc ? loc.status : loc.retention_decision;
                  const metaText =
                    'detail' in loc && loc.detail
                      ? loc.detail
                      : 'records_found' in loc
                      ? `${loc.records_found} matching record(s) · ${loc.record_type}`
                      : '';
                  return (
                    <div
                      key={`${loc.location}-${idx}`}
                      className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-card)] p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                    >
                      <div className="flex items-start gap-2.5 min-w-0">
                        <Database size={14} className="text-[#06B6D4] mt-0.5 shrink-0" />
                        <div className="min-w-0">
                          <p className="font-mono text-xs font-semibold text-[var(--text-primary)] break-all">
                            {loc.location}
                          </p>
                          {metaText && <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">{metaText}</p>}
                        </div>
                      </div>
                      <Badge tone={statusTone(decision)} size="xs" mono>
                        {decision}
                      </Badge>
                    </div>
                  );
                })}
              </div>
            </div>
          </>
        )}
      </Drawer>

      {/* Execute Confirmation Dialog */}
      <ConfirmDialog
        open={Boolean(executeTarget)}
        onClose={() => setExecuteTarget(null)}
        onConfirm={handleConfirmExecute}
        variant="warning"
        title="Execute Approved Erasure Policy"
        subtitle={executeTarget ? `Request ${executeTarget.request_id.slice(0, 12)} · ${executeTarget.user_id}` : undefined}
        description="This action runs the backend erasure executor against the disposable test_seed_app sandbox. Records under statutory retention, immutable backups, or append-only logs will remain retained and flagged as exceptions."
        consequences={[
          'Only disposable test_seed_app data is modified; seed_app stays untouched.',
          'Each location outcome is recorded individually (ERASED, ANONYMIZED, or EXCEPTION_*).',
          'Verification results feed into the HMAC-signed evidence certificate.',
        ]}
        confirmLabel="Execute Policy"
        loading={busy}
      />

      {/* Signed Certificate Modal */}
      <Modal
        open={Boolean(certificate)}
        onClose={() => setCertificate(null)}
        size="lg"
        title={certificate ? `Signed Evidence Certificate` : 'Certificate'}
        subtitle={certificate ? `${certificate.certificate_id} · ${certificate.signature_algo}` : undefined}
        icon={
          <div className="p-2 rounded-xl bg-emerald-50 border border-emerald-200 text-[#16A34A] dark:bg-emerald-500/15 dark:border-emerald-500/30">
            <Award size={20} />
          </div>
        }
        footer={
          certificate ? (
            <>
              <Button variant="secondary" onClick={() => setCertificate(null)}>
                Close
              </Button>
              <Button variant="success" leftIcon={<Download size={14} />} onClick={downloadCertJson}>
                Download JSON
              </Button>
            </>
          ) : null
        }
      >
        {certificate && (
          <div className="space-y-4 text-xs">
            <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 dark:bg-emerald-500/10 dark:border-emerald-500/30 p-3.5 text-emerald-900 dark:text-emerald-200 leading-relaxed">
              {certificate.honesty_statement}
            </div>

            <div className="grid md:grid-cols-2 gap-3">
              <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-subtle)] p-3.5 space-y-1.5">
                <p className="font-bold text-[#15803D] dark:text-emerald-300">
                  Erased / Anonymized ({certificate.erased_or_anonymized.length})
                </p>
                {certificate.erased_or_anonymized.length === 0 ? (
                  <p className="text-[var(--text-muted)] italic">None</p>
                ) : (
                  certificate.erased_or_anonymized.map((e, i) => (
                    <p key={i} className="font-mono text-[11px] text-[var(--text-primary)] break-all">
                      {e.location} &mdash; <span className="text-[#16A34A] font-semibold">{e.status}</span>
                    </p>
                  ))
                )}
              </div>

              <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-subtle)] p-3.5 space-y-1.5">
                <p className="font-bold text-[#B45309] dark:text-amber-300">
                  Retained Exceptions ({certificate.retention_exceptions.length})
                </p>
                {certificate.retention_exceptions.length === 0 ? (
                  <p className="text-[var(--text-muted)] italic">None</p>
                ) : (
                  certificate.retention_exceptions.map((e, i) => (
                    <p key={i} className="font-mono text-[11px] text-[var(--text-primary)] break-all">
                      {e.location} &mdash; <span className="text-[#D97706] font-semibold">{e.status}</span>
                    </p>
                  ))
                )}
              </div>
            </div>

            <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-subtle)] p-3">
              <div className="flex items-center justify-between mb-1">
                <span className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  HMAC Signature
                </span>
                <CopyButton value={certificate.signature} label="Copy" />
              </div>
              <p className="font-mono text-[11px] text-[var(--text-primary)] break-all">{certificate.signature}</p>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
