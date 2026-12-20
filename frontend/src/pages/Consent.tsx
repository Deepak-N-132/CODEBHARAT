import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ShieldCheck,
  ShieldX,
  Send,
  Clock,
  CheckCircle2,
  XCircle,
  History,
  GitBranch,
  Scale,
  Search,
  RotateCcw,
  Eye,
  HelpCircle,
  LayoutGrid,
  Table2,
  Plus,
  RefreshCw,
} from 'lucide-react';
import { api, extractErrorMessage } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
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

interface PurposeState {
  purpose: string;
  label: string;
  description: string;
  legal_basis: string;
  data_categories: string[];
  downstream_systems: string[];
  allowed_fields: string[];
  fields: string[];
  status: 'GRANTED' | 'WITHDRAWN' | 'NEVER_ASKED' | 'EXPIRED';
  version: number;
  granted_at?: string | null;
  withdrawn_at?: string | null;
  expires_at: string | null;
  updated_at?: string | null;
  actor?: string | null;
  is_expired?: boolean;
}

interface HistoryEntry {
  event_id: string;
  purpose: string;
  previous_status: string;
  new_status: string;
  occurred_at: string;
  actor: string;
  event_hash: string;
}

interface PropagationEntry {
  id: number;
  purpose: string;
  target_system: string;
  action: string;
  status: string;
}

interface ConsentOverview {
  user_id: string;
  purposes: PurposeState[];
  history: HistoryEntry[];
  propagations: PropagationEntry[];
}

interface PolicyResult {
  decision: 'ALLOW' | 'DENY';
  allowed: boolean;
  reason_code: string;
  matched_policy: string;
  policy_version: string;
  evaluated_checks: Array<{ check: string; passed: boolean; detail: string }>;
}

interface SubjectSummary {
  id: string;
  name?: string;
  email?: string;
}

function statusTone(status: string): BadgeTone {
  if (status === 'GRANTED') return 'success';
  if (status === 'WITHDRAWN') return 'danger';
  if (status === 'EXPIRED') return 'warning';
  return 'neutral';
}

function fmtDate(val?: string | null) {
  if (!val) return '—';
  return val.replace('T', ' ').slice(0, 19) + ' UTC';
}

export default function Consent() {
  const { user } = useAuth();
  const { toast } = useToast();
  const isStaff = user?.role !== 'customer';

  const [userIdInput, setUserIdInput] = useState(user?.subject_id || '');
  const [activeUserId, setActiveUserId] = useState(user?.subject_id || '');
  const [subjects, setSubjects] = useState<SubjectSummary[]>([]);
  const [overview, setOverview] = useState<ConsentOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Filters & view
  const [purposeFilter, setPurposeFilter] = useState('ALL');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [viewMode, setViewMode] = useState<'table' | 'cards'>('table');

  // Modals & Drawer
  const [detailPurpose, setDetailPurpose] = useState<PurposeState | null>(null);
  const [grantModalOpen, setGrantModalOpen] = useState(false);
  const [grantTargetPurpose, setGrantTargetPurpose] = useState<string>('marketing_sms');
  const [grantFields, setGrantFields] = useState<string[]>([]);
  const [grantSource, setGrantSource] = useState('command_center');
  const [grantError, setGrantError] = useState('');
  const [withdrawTarget, setWithdrawTarget] = useState<PurposeState | null>(null);
  const [expireTarget, setExpireTarget] = useState<PurposeState | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Gateway test & Policy sandbox
  const [testingGateway, setTestingGateway] = useState(false);
  const [gatewayResult, setGatewayResult] = useState<{ blocked: boolean; message: string; reason?: string } | null>(null);
  const [polPurpose, setPolPurpose] = useState('marketing_sms');
  const [polCategory, setPolCategory] = useState('contact');
  const [polAction, setPolAction] = useState('send_marketing');
  const [evaluatingPolicy, setEvaluatingPolicy] = useState(false);
  const [polResult, setPolResult] = useState<PolicyResult | null>(null);

  const loadOverview = useCallback(
    async (uid: string, showToastOnError = false) => {
      setLoading(true);
      setError('');
      try {
        const res = await api.get<ConsentOverview>(`/api/consents/${encodeURIComponent(uid)}`);
        setOverview(res.data);
        setActiveUserId(res.data.user_id);
        setDetailPurpose((prev) =>
          prev ? res.data.purposes.find((p) => p.purpose === prev.purpose) || null : null
        );
      } catch (err) {
        const msg = extractErrorMessage(err, `Unable to load consent records for "${uid}".`);
        setError(msg);
        setOverview(null);
        if (showToastOnError) toast('error', 'Load failed', msg);
      } finally {
        setLoading(false);
      }
    },
    [toast]
  );

  useEffect(() => {
    let active = true;
    const loadInitial = (uid: string) => {
      setActiveUserId(uid);
      setUserIdInput(uid);
      api
        .get<ConsentOverview>(`/api/consents/${encodeURIComponent(uid)}`)
        .then((res) => {
          if (!active) return;
          setOverview(res.data);
          setActiveUserId(res.data.user_id);
        })
        .catch((err) => {
          if (!active) return;
          setError(extractErrorMessage(err, `Unable to load consent records for "${uid}".`));
          setOverview(null);
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    };

    if (user?.subject_id) {
      loadInitial(user.subject_id);
    } else {
      api
        .get<{ users: SubjectSummary[] }>('/api/consents/users?limit=25')
        .then((res) => {
          if (!active) return;
          const list = res.data.users || [];
          setSubjects(list);
          if (list.length > 0) {
            loadInitial(list[0].id);
          } else {
            setLoading(false);
          }
        })
        .catch(() => {
          if (active) setLoading(false);
        });
    }

    return () => {
      active = false;
    };
  }, [user?.subject_id]);

  useEffect(() => {
    if (!isStaff || subjects.length > 0) return;
    api
      .get<{ users: SubjectSummary[] }>('/api/consents/users?limit=25')
      .then((res) => setSubjects(res.data.users || []))
      .catch(() => setSubjects([]));
  }, [isStaff, subjects.length]);

  const counts = useMemo(() => {
    const list = overview?.purposes || [];
    return {
      granted: list.filter((p) => p.status === 'GRANTED').length,
      withdrawn: list.filter((p) => p.status === 'WITHDRAWN').length,
      expired: list.filter((p) => p.status === 'EXPIRED').length,
      neverAsked: list.filter((p) => p.status === 'NEVER_ASKED').length,
    };
  }, [overview]);

  const filteredPurposes = useMemo(() => {
    const list = overview?.purposes || [];
    return list.filter((p) => {
      if (purposeFilter !== 'ALL' && p.purpose !== purposeFilter) return false;
      if (statusFilter !== 'ALL' && p.status !== statusFilter) return false;
      return true;
    });
  }, [overview, purposeFilter, statusFilter]);

  const hasFilters = purposeFilter !== 'ALL' || statusFilter !== 'ALL';

  const openGrantModal = (purposeObj?: PurposeState) => {
    const target = purposeObj || overview?.purposes[0];
    if (!target) return;
    setGrantTargetPurpose(target.purpose);
    setGrantFields([...target.allowed_fields]);
    setGrantSource('command_center');
    setGrantError('');
    setGrantModalOpen(true);
  };

  const selectedGrantPurposeObj = useMemo(
    () => overview?.purposes.find((p) => p.purpose === grantTargetPurpose) || null,
    [overview, grantTargetPurpose]
  );

  const toggleGrantField = (field: string) => {
    setGrantFields((prev) =>
      prev.includes(field) ? prev.filter((f) => f !== field) : [...prev, field]
    );
  };

  const handleGrantSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedGrantPurposeObj) return;
    if (grantFields.length === 0) {
      setGrantError('Select at least one permitted data field before granting consent.');
      return;
    }
    setSubmitting(true);
    setGrantError('');
    try {
      const res = await api.post<{ overview: ConsentOverview }>('/api/consents', {
        user_id: activeUserId,
        purpose: selectedGrantPurposeObj.purpose,
        fields: grantFields,
        source: grantSource.trim() || 'command_center',
      });
      setOverview(res.data.overview);
      setGrantModalOpen(false);
      setDetailPurpose((prev) =>
        prev?.purpose === selectedGrantPurposeObj.purpose
          ? res.data.overview.purposes.find((p) => p.purpose === prev.purpose) || null
          : prev
      );
      toast(
        'success',
        'Consent granted',
        `"${selectedGrantPurposeObj.label}" granted for ${activeUserId}.`
      );
    } catch (err) {
      const msg = extractErrorMessage(err, 'Failed to grant consent.');
      setGrantError(msg);
      toast('error', 'Grant failed', msg);
    } finally {
      setSubmitting(false);
    }
  };

  const handleConfirmWithdraw = async () => {
    if (!withdrawTarget) return;
    setSubmitting(true);
    try {
      const res = await api.post<{ overview: ConsentOverview }>(
        `/api/consents/${withdrawTarget.purpose}/withdraw?user_id=${encodeURIComponent(activeUserId)}`
      );
      setOverview(res.data.overview);
      setDetailPurpose((prev) =>
        prev?.purpose === withdrawTarget.purpose
          ? res.data.overview.purposes.find((p) => p.purpose === prev.purpose) || null
          : prev
      );
      toast(
        'success',
        'Consent withdrawn',
        `Suppression propagated for "${withdrawTarget.label}" (${activeUserId}).`
      );
      setWithdrawTarget(null);
    } catch (err) {
      const msg = extractErrorMessage(err, 'Failed to withdraw consent.');
      toast('error', 'Withdrawal failed', msg);
    } finally {
      setSubmitting(false);
    }
  };

  const handleConfirmExpire = async () => {
    if (!expireTarget) return;
    setSubmitting(true);
    try {
      const res = await api.post<ConsentOverview>(
        `/api/consents/${encodeURIComponent(activeUserId)}/${expireTarget.purpose}/expire-demo`
      );
      setOverview(res.data);
      setDetailPurpose((prev) =>
        prev?.purpose === expireTarget.purpose
          ? res.data.purposes.find((p) => p.purpose === prev.purpose) || null
          : prev
      );
      toast(
        'warning',
        'Consent expiry simulated',
        `"${expireTarget.label}" is now marked EXPIRED for demo verification.`
      );
      setExpireTarget(null);
    } catch (err) {
      toast('error', 'Expiry simulation failed', extractErrorMessage(err, 'Failed to simulate expiry.'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleTestMarketing = async () => {
    setTestingGateway(true);
    setGatewayResult(null);
    try {
      const res = await api.post<{ message?: string }>(
        `/api/gateway/marketing/send/${encodeURIComponent(activeUserId)}`
      );
      const msg = res.data.message || 'Marketing SMS allowed and forwarded.';
      setGatewayResult({ blocked: false, message: msg });
      toast('success', 'Gateway Allowed (HTTP 200)', msg);
    } catch (err: unknown) {
      const anyErr = err as { response?: { status?: number; data?: { detail?: string } } };
      if (anyErr.response?.status === 403) {
        const msg = anyErr.response.data?.detail || 'Blocked by backend consent policy.';
        setGatewayResult({ blocked: true, message: msg, reason: 'HTTP 403' });
        toast('warning', 'Gateway Blocked (HTTP 403)', msg);
      } else {
        const msg = extractErrorMessage(err, 'Gateway request failed.');
        toast('error', 'Gateway error', msg);
      }
    } finally {
      setTestingGateway(false);
    }
  };

  const handleEvaluatePolicy = async () => {
    setEvaluatingPolicy(true);
    try {
      const res = await api.post<PolicyResult>('/api/policy/evaluate', {
        subject_id: activeUserId,
        purpose: polPurpose,
        data_category: polCategory,
        action: polAction,
      });
      setPolResult(res.data);
      toast(
        res.data.allowed ? 'success' : 'warning',
        `Policy ${res.data.decision}`,
        res.data.reason_code
      );
    } catch (err) {
      toast('error', 'Policy evaluation failed', extractErrorMessage(err));
    } finally {
      setEvaluatingPolicy(false);
    }
  };

  const handleSubjectSearch = (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = userIdInput.trim();
    if (!cleaned) return;
    setGatewayResult(null);
    void loadOverview(cleaned, true);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Consent Management"
        description="Manage and monitor purpose-specific user permissions."
        meta={
          activeUserId ? (
            <Badge tone="navy" mono>
              Subject: {activeUserId}
            </Badge>
          ) : undefined
        }
        actions={
          <>
            <Button
              variant="secondary"
              leftIcon={<RefreshCw size={14} />}
              loading={loading}
              disabled={!activeUserId}
              onClick={() => activeUserId && void loadOverview(activeUserId, true)}
            >
              Refresh
            </Button>
            {overview && overview.purposes.length > 0 && (
              <Button variant="cyan" leftIcon={<Plus size={15} />} onClick={() => openGrantModal()}>
                Grant Consent
              </Button>
            )}
          </>
        }
      />

      {error && <ErrorState message={error} onRetry={() => void loadOverview(activeUserId, true)} />}

      {/* Overview Stat Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Granted"
          value={counts.granted}
          description="Active permitted purposes"
          icon={<ShieldCheck size={18} />}
          accent="success"
          active={statusFilter === 'GRANTED'}
          onClick={() => setStatusFilter((s) => (s === 'GRANTED' ? 'ALL' : 'GRANTED'))}
        />
        <StatCard
          label="Withdrawn"
          value={counts.withdrawn}
          description="Revoked & suppressed"
          icon={<ShieldX size={18} />}
          accent="danger"
          active={statusFilter === 'WITHDRAWN'}
          onClick={() => setStatusFilter((s) => (s === 'WITHDRAWN' ? 'ALL' : 'WITHDRAWN'))}
        />
        <StatCard
          label="Never Asked"
          value={counts.neverAsked}
          description="No consent captured yet"
          icon={<HelpCircle size={18} />}
          accent="slate"
          active={statusFilter === 'NEVER_ASKED'}
          onClick={() => setStatusFilter((s) => (s === 'NEVER_ASKED' ? 'ALL' : 'NEVER_ASKED'))}
        />
        <StatCard
          label="Expired"
          value={counts.expired}
          description="Past configured validity window"
          icon={<Clock size={18} />}
          accent="warning"
          active={statusFilter === 'EXPIRED'}
          onClick={() => setStatusFilter((s) => (s === 'EXPIRED' ? 'ALL' : 'EXPIRED'))}
        />
      </div>

      {/* Search & Filter Toolbar */}
      <div className="cg-card rounded-2xl p-4 flex flex-col lg:flex-row lg:items-center gap-3">
        {isStaff && (
          <form onSubmit={handleSubjectSearch} className="flex items-center gap-2 lg:w-[320px]">
            <div className="relative flex-1">
              <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--text-muted)]" />
              <input
                list="consent-user-suggestions"
                value={userIdInput}
                onChange={(e) => setUserIdInput(e.target.value)}
                placeholder="Search dataset user ID"
                aria-label="Search user ID"
                className="cg-input w-full rounded-lg pl-9 pr-3 py-2 text-xs font-mono"
              />
              {subjects.length > 0 && (
                <datalist id="consent-user-suggestions">
                  {subjects.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name || u.email || u.id}
                    </option>
                  ))}
                </datalist>
              )}
            </div>
            <Button type="submit" variant="primary" size="sm">
              Load
            </Button>
          </form>
        )}

        <div className="flex flex-wrap items-center gap-2 flex-1">
          <select
            value={purposeFilter}
            onChange={(e) => setPurposeFilter(e.target.value)}
            aria-label="Filter by consent purpose"
            className="cg-input rounded-lg px-3 py-2 text-xs"
          >
            <option value="ALL">All Purposes</option>
            {(overview?.purposes || []).map((p) => (
              <option key={p.purpose} value={p.purpose}>
                {p.label}
              </option>
            ))}
          </select>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter by consent status"
            className="cg-input rounded-lg px-3 py-2 text-xs"
          >
            <option value="ALL">All Statuses</option>
            <option value="GRANTED">GRANTED</option>
            <option value="WITHDRAWN">WITHDRAWN</option>
            <option value="EXPIRED">EXPIRED</option>
            <option value="NEVER_ASKED">NEVER_ASKED</option>
          </select>

          {hasFilters && (
            <Button
              variant="ghost"
              size="sm"
              leftIcon={<RotateCcw size={13} />}
              onClick={() => {
                setPurposeFilter('ALL');
                setStatusFilter('ALL');
              }}
            >
              Clear filters
            </Button>
          )}
        </div>

        <div className="inline-flex rounded-lg p-0.5 bg-[var(--bg-subtle)] border border-[var(--border-default)] self-start lg:self-auto">
          <button
            type="button"
            onClick={() => setViewMode('table')}
            aria-label="Table view"
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-medium transition-colors cursor-pointer ${
              viewMode === 'table'
                ? 'bg-[var(--bg-card)] text-[var(--text-primary)] shadow-xs'
                : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
            }`}
          >
            <Table2 size={14} /> Table
          </button>
          <button
            type="button"
            onClick={() => setViewMode('cards')}
            aria-label="Cards view"
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-medium transition-colors cursor-pointer ${
              viewMode === 'cards'
                ? 'bg-[var(--bg-card)] text-[var(--text-primary)] shadow-xs'
                : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
            }`}
          >
            <LayoutGrid size={14} /> Cards
          </button>
        </div>
      </div>

      {/* Consent Records Table or Cards */}
      {loading && !overview ? (
        <div className="cg-card rounded-2xl overflow-hidden">
          <TableSkeleton rows={4} />
        </div>
      ) : filteredPurposes.length === 0 ? (
        <div className="cg-card rounded-2xl">
          <EmptyState
            title="No matching consent records"
            description="Adjust your filters or load a different subject ID."
            action={
              hasFilters ? (
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    setPurposeFilter('ALL');
                    setStatusFilter('ALL');
                  }}
                >
                  Clear filters
                </Button>
              ) : undefined
            }
          />
        </div>
      ) : viewMode === 'table' ? (
        <div className="cg-card rounded-2xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[var(--bg-subtle)] text-[var(--text-secondary)] uppercase tracking-wider text-[11px] border-b border-[var(--border-default)]">
                <tr>
                  <th className="px-4 py-3 font-semibold">User ID</th>
                  <th className="px-4 py-3 font-semibold">Consent Purpose</th>
                  <th className="px-4 py-3 font-semibold">Permitted Fields</th>
                  <th className="px-4 py-3 font-semibold">Toggle</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold">Last Updated</th>
                  <th className="px-4 py-3 font-semibold text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {filteredPurposes.map((p) => (
                  <tr
                    key={p.purpose}
                    onClick={() => setDetailPurpose(p)}
                    className="hover:bg-[var(--bg-subtle)]/60 transition-colors cursor-pointer"
                  >
                    <td className="px-4 py-3.5 font-mono font-semibold text-[var(--text-primary)] whitespace-nowrap">
                      {activeUserId}
                    </td>
                    <td className="px-4 py-3.5">
                      <p className="font-semibold text-[var(--text-primary)]">{p.label}</p>
                      <p className="font-mono text-[11px] text-[var(--text-muted)] mt-0.5">
                        {p.purpose} &middot; v{p.version}
                      </p>
                    </td>
                    <td className="px-4 py-3.5">
                      <div className="flex flex-wrap gap-1">
                        {p.fields.map((f) => (
                          <span
                            key={f}
                            className="px-1.5 py-0.5 rounded bg-[var(--bg-subtle)] border border-[var(--border-default)] font-mono text-[10px] text-[var(--text-secondary)]"
                          >
                            {f}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="px-4 py-3.5" onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        role="switch"
                        aria-checked={p.status === 'GRANTED'}
                        aria-label={`${p.status === 'GRANTED' ? 'Withdraw' : 'Grant'} ${p.label}`}
                        onClick={() => (p.status === 'GRANTED' ? setWithdrawTarget(p) : openGrantModal(p))}
                        className={`relative inline-flex h-5 w-9 items-center rounded-full transition-colors cursor-pointer ${
                          p.status === 'GRANTED' ? 'bg-[#16A34A]' : 'bg-slate-300 dark:bg-slate-600'
                        }`}
                      >
                        <span
                          className={`inline-block h-3.5 w-3.5 rounded-full bg-white shadow transition-transform ${
                            p.status === 'GRANTED' ? 'translate-x-[18px]' : 'translate-x-[3px]'
                          }`}
                        />
                      </button>
                    </td>
                    <td className="px-4 py-3.5">
                      <Badge tone={statusTone(p.status)} dot>
                        {p.status}
                      </Badge>
                    </td>
                    <td className="px-4 py-3.5 font-mono text-[11px] text-[var(--text-secondary)] whitespace-nowrap">
                      {fmtDate(p.updated_at || p.withdrawn_at || p.granted_at)}
                    </td>
                    <td className="px-4 py-3.5" onClick={(e) => e.stopPropagation()}>
                      <div className="flex items-center justify-end gap-1.5">
                        <Button
                          size="xs"
                          variant="ghost"
                          leftIcon={<Eye size={13} />}
                          onClick={() => setDetailPurpose(p)}
                        >
                          Details
                        </Button>
                        {p.status !== 'GRANTED' && (
                          <Button
                            size="xs"
                            variant="successSoft"
                            onClick={() => openGrantModal(p)}
                          >
                            Grant
                          </Button>
                        )}
                        {p.status !== 'WITHDRAWN' && (
                          <Button
                            size="xs"
                            variant="dangerSoft"
                            onClick={() => setWithdrawTarget(p)}
                          >
                            Withdraw
                          </Button>
                        )}
                        {isStaff && p.status === 'GRANTED' && (
                          <Button
                            size="xs"
                            variant="warningSoft"
                            onClick={() => setExpireTarget(p)}
                            title="Simulate expiry for demo verification"
                          >
                            <Clock size={12} />
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {filteredPurposes.map((p) => (
            <div
              key={p.purpose}
              className="cg-card cg-card-hover rounded-2xl p-5 flex flex-col justify-between gap-4"
            >
              <div className="space-y-2.5">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="text-sm font-bold text-[var(--text-primary)]">{p.label}</h3>
                    <p className="font-mono text-[11px] text-[var(--text-muted)] mt-0.5">
                      {p.purpose} &middot; v{p.version} &middot; {p.legal_basis}
                    </p>
                  </div>
                  <Badge tone={statusTone(p.status)} dot>
                    {p.status}
                  </Badge>
                </div>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed">{p.description}</p>
                <div className="flex flex-wrap gap-1.5">
                  {p.fields.map((f) => (
                    <span
                      key={f}
                      className="px-2 py-0.5 rounded-md bg-[var(--bg-subtle)] border border-[var(--border-default)] font-mono text-[10px] text-[var(--text-secondary)]"
                    >
                      {f}
                    </span>
                  ))}
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-[var(--border-subtle)]">
                <Button size="xs" variant="ghost" leftIcon={<Eye size={13} />} onClick={() => setDetailPurpose(p)}>
                  View Details
                </Button>
                <div className="flex flex-wrap gap-1.5">
                  {p.status !== 'GRANTED' && (
                    <Button size="xs" variant="successSoft" leftIcon={<ShieldCheck size={13} />} onClick={() => openGrantModal(p)}>
                      Grant
                    </Button>
                  )}
                  {p.status !== 'WITHDRAWN' && (
                    <Button size="xs" variant="dangerSoft" leftIcon={<ShieldX size={13} />} onClick={() => setWithdrawTarget(p)}>
                      Withdraw
                    </Button>
                  )}
                  {isStaff && p.status === 'GRANTED' && (
                    <Button size="xs" variant="warningSoft" leftIcon={<Clock size={12} />} onClick={() => setExpireTarget(p)}>
                      Expire Demo
                    </Button>
                  )}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Live Enforcement Gateway Banner */}
      <div className="rounded-2xl bg-[#0B1220] text-white p-6 flex flex-col lg:flex-row lg:items-center justify-between gap-5 relative overflow-hidden">
        <div className="cg-dot-pattern absolute inset-0 opacity-20 pointer-events-none" />
        <div className="relative z-10 space-y-1.5">
          <div className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-cyan-300">
            <Send size={12} /> Live Enforcement Check
          </div>
          <h2 className="text-base font-bold text-white">Protected Marketing SMS Gateway</h2>
          <p className="text-xs text-slate-300 max-w-2xl">
            Tests <code className="font-mono text-cyan-300">POST /api/gateway/marketing/send/{activeUserId}</code>.
            When <span className="font-mono">marketing_sms</span> consent is withdrawn or expired, the gateway blocks
            execution with <strong className="text-red-300">HTTP 403</strong>.
          </p>
        </div>
        <Button
          variant="cyan"
          size="lg"
          loading={testingGateway}
          disabled={!activeUserId}
          leftIcon={<Send size={15} />}
          onClick={() => void handleTestMarketing()}
          className="relative z-10 shrink-0"
        >
          Attempt Marketing SMS
        </Button>
      </div>

      {gatewayResult && (
        <div
          role="status"
          className={`animate-fade-in flex items-start gap-3 p-4 rounded-xl border text-xs ${
            gatewayResult.blocked
              ? 'bg-red-50 border-red-200 text-red-800 dark:bg-red-500/12 dark:border-red-500/30 dark:text-red-200'
              : 'bg-emerald-50 border-emerald-200 text-emerald-800 dark:bg-emerald-500/12 dark:border-emerald-500/30 dark:text-emerald-200'
          }`}
        >
          {gatewayResult.blocked ? (
            <XCircle size={18} className="shrink-0 mt-0.5 text-[#EF4444]" />
          ) : (
            <CheckCircle2 size={18} className="shrink-0 mt-0.5 text-[#16A34A]" />
          )}
          <div>
            <p className="font-bold">
              {gatewayResult.blocked
                ? 'Blocked by Privacy Gateway (HTTP 403)'
                : 'Allowed by Privacy Gateway (HTTP 200)'}
            </p>
            <p className="mt-0.5 opacity-90">{gatewayResult.message}</p>
          </div>
        </div>
      )}

      {/* PBAC/ABAC Policy Evaluation Sandbox */}
      <div className="cg-card rounded-2xl p-5 sm:p-6 space-y-4">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-xl bg-teal-50 dark:bg-teal-500/15 text-[#0F766E] dark:text-teal-300">
            <Scale size={18} />
          </div>
          <div>
            <h2 className="text-sm font-bold text-[var(--text-primary)]">PBAC / ABAC Policy Evaluation Sandbox</h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Simulate policy checks against real backend consent rules for <span className="font-mono">{activeUserId}</span>.
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <select value={polPurpose} onChange={(e) => setPolPurpose(e.target.value)} aria-label="Policy purpose" className="cg-input rounded-lg px-3 py-2 text-xs font-mono">
            <option value="marketing_sms">marketing_sms</option>
            <option value="order_service">order_service</option>
            <option value="support_response">support_response</option>
            <option value="analytics">analytics</option>
          </select>
          <select value={polCategory} onChange={(e) => setPolCategory(e.target.value)} aria-label="Policy data category" className="cg-input rounded-lg px-3 py-2 text-xs font-mono">
            <option value="contact">contact</option>
            <option value="profile">profile</option>
            <option value="shipping">shipping</option>
            <option value="support_text">support_text</option>
            <option value="location">location</option>
            <option value="telemetry">telemetry</option>
          </select>
          <select value={polAction} onChange={(e) => setPolAction(e.target.value)} aria-label="Policy action" className="cg-input rounded-lg px-3 py-2 text-xs font-mono">
            <option value="send_marketing">send_marketing</option>
            <option value="fulfill_order">fulfill_order</option>
            <option value="respond_ticket">respond_ticket</option>
            <option value="analytics_profile">analytics_profile</option>
            <option value="read_profile">read_profile</option>
            <option value="export_bulk">export_bulk</option>
          </select>
          <Button variant="primary" loading={evaluatingPolicy} onClick={() => void handleEvaluatePolicy()}>
            Evaluate Decision
          </Button>
        </div>

        {polResult && (
          <div
            className={`animate-fade-in p-4 rounded-xl border text-xs ${
              polResult.allowed
                ? 'bg-emerald-50/70 border-emerald-200 dark:bg-emerald-500/10 dark:border-emerald-500/30'
                : 'bg-red-50/70 border-red-200 dark:bg-red-500/10 dark:border-red-500/30'
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <Badge tone={polResult.allowed ? 'success' : 'danger'} dot>
                {polResult.decision} — {polResult.reason_code}
              </Badge>
              <span className="font-mono text-[11px] text-[var(--text-secondary)]">
                {polResult.matched_policy} &middot; v{polResult.policy_version}
              </span>
            </div>
            <div className="grid sm:grid-cols-2 gap-2.5">
              {polResult.evaluated_checks.map((c) => (
                <div
                  key={c.check}
                  className="bg-[var(--bg-card)] border border-[var(--border-default)] rounded-lg p-3 flex items-start gap-2"
                >
                  {c.passed ? (
                    <CheckCircle2 size={14} className="text-[#16A34A] shrink-0 mt-0.5" />
                  ) : (
                    <XCircle size={14} className="text-[#EF4444] shrink-0 mt-0.5" />
                  )}
                  <div>
                    <p className="font-mono font-semibold text-[var(--text-primary)]">{c.check}</p>
                    <p className="text-[var(--text-secondary)] mt-0.5">{c.detail}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* History & Propagation Panels */}
      {overview && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          <div className="cg-card rounded-2xl p-5">
            <h3 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2 mb-3">
              <History size={16} className="text-[#06B6D4]" /> Consent Version History
            </h3>
            {overview.history.length === 0 ? (
              <EmptyState compact title="No history yet" description="Consent changes will appear here." />
            ) : (
              <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
                {overview.history.map((h) => (
                  <div
                    key={h.event_id}
                    className="text-xs bg-[var(--bg-subtle)]/70 border border-[var(--border-default)] rounded-xl p-3 flex justify-between gap-3"
                  >
                    <div className="min-w-0">
                      <span className="font-mono font-semibold text-[var(--text-primary)]">{h.purpose}</span>{' '}
                      <span className="text-[var(--text-secondary)]">
                        {h.previous_status} &rarr; <strong className="text-[var(--text-primary)]">{h.new_status}</strong>
                      </span>
                      <p className="text-[11px] text-[var(--text-muted)] mt-0.5 font-mono truncate">
                        by {h.actor} &middot; {h.event_hash.slice(0, 12)}…
                      </p>
                    </div>
                    <span className="text-[11px] text-[var(--text-muted)] whitespace-nowrap font-mono shrink-0">
                      {h.occurred_at.slice(0, 19).replace('T', ' ')}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="cg-card rounded-2xl p-5">
            <h3 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2 mb-3">
              <GitBranch size={16} className="text-[#F59E0B]" /> Withdrawal Propagation Log
            </h3>
            {overview.propagations.length === 0 ? (
              <EmptyState compact title="No propagations recorded" description="Downstream suppression logs appear here." />
            ) : (
              <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
                {overview.propagations.map((pr) => (
                  <div
                    key={pr.id}
                    className="text-xs bg-[var(--bg-subtle)]/70 border border-[var(--border-default)] rounded-xl p-3 flex items-center justify-between gap-3"
                  >
                    <div className="min-w-0">
                      <p className="font-mono font-semibold text-[var(--text-primary)] truncate">{pr.target_system}</p>
                      <div className="mt-1">
                        <Badge
                          size="xs"
                          tone={pr.action === 'SUPPRESS_PROCESSING' ? 'danger' : 'success'}
                        >
                          {pr.action} &middot; {pr.status}
                        </Badge>
                      </div>
                    </div>
                    <span className="font-mono text-[11px] text-[var(--text-secondary)] shrink-0">{pr.purpose}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Grant Consent Modal */}
      <Modal
        open={grantModalOpen}
        onClose={() => !submitting && setGrantModalOpen(false)}
        closeOnOverlayClick={!submitting}
        title="Grant Purpose-Specific Consent"
        subtitle={`Record explicit permission for ${activeUserId} using configured purpose rules.`}
        icon={
          <div className="p-2 rounded-xl bg-emerald-50 border border-emerald-200 text-[#16A34A] dark:bg-emerald-500/15 dark:border-emerald-500/30">
            <ShieldCheck size={20} />
          </div>
        }
        footer={
          <>
            <Button variant="secondary" disabled={submitting} onClick={() => setGrantModalOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="success"
              loading={submitting}
              type="submit"
              form="grant-consent-form"
              leftIcon={<ShieldCheck size={14} />}
            >
              Confirm Grant
            </Button>
          </>
        }
      >
        <form id="grant-consent-form" onSubmit={handleGrantSubmit} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-[var(--text-primary)] mb-1">User ID</label>
              <input value={activeUserId} disabled className="cg-input w-full rounded-lg px-3 py-2 text-xs font-mono" />
            </div>
            <div>
              <label className="block text-xs font-semibold text-[var(--text-primary)] mb-1">Source</label>
              <input
                value={grantSource}
                onChange={(e) => setGrantSource(e.target.value)}
                className="cg-input w-full rounded-lg px-3 py-2 text-xs font-mono"
                placeholder="command_center"
              />
            </div>
          </div>

          <div>
            <label htmlFor="grant-purpose-select" className="block text-xs font-semibold text-[var(--text-primary)] mb-1">
              Consent Purpose
            </label>
            <select
              id="grant-purpose-select"
              value={grantTargetPurpose}
              onChange={(e) => {
                const next = e.target.value;
                setGrantTargetPurpose(next);
                const found = overview?.purposes.find((p) => p.purpose === next);
                setGrantFields(found ? [...found.allowed_fields] : []);
                setGrantError('');
              }}
              className="cg-input w-full rounded-lg px-3 py-2 text-xs"
            >
              {(overview?.purposes || []).map((p) => (
                <option key={p.purpose} value={p.purpose}>
                  {p.label} ({p.purpose})
                </option>
              ))}
            </select>
            {selectedGrantPurposeObj && (
              <p className="text-[11px] text-[var(--text-secondary)] mt-1.5 leading-relaxed">
                {selectedGrantPurposeObj.description} &middot; Legal basis: {selectedGrantPurposeObj.legal_basis}
              </p>
            )}
          </div>

          {selectedGrantPurposeObj && (
            <div>
              <p className="text-xs font-semibold text-[var(--text-primary)] mb-2">
                Permitted Data Fields ({grantFields.length}/{selectedGrantPurposeObj.allowed_fields.length})
              </p>
              <div className="grid grid-cols-2 gap-2">
                {selectedGrantPurposeObj.allowed_fields.map((field) => {
                  const checked = grantFields.includes(field);
                  return (
                    <label
                      key={field}
                      className={`flex items-center gap-2 px-3 py-2 rounded-lg border text-xs font-mono cursor-pointer transition-colors ${
                        checked
                          ? 'bg-cyan-50/70 border-[#06B6D4] text-[#0891B2] dark:bg-cyan-500/12 dark:text-cyan-300'
                          : 'bg-[var(--bg-subtle)] border-[var(--border-default)] text-[var(--text-secondary)]'
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleGrantField(field)}
                        className="accent-[#06B6D4]"
                      />
                      <span>{field}</span>
                    </label>
                  );
                })}
              </div>
            </div>
          )}

          {grantError && (
            <p role="alert" className="text-xs text-[#EF4444] font-medium">
              {grantError}
            </p>
          )}
        </form>
      </Modal>

      {/* Withdraw Consent Confirmation Dialog */}
      <ConfirmDialog
        open={Boolean(withdrawTarget)}
        onClose={() => setWithdrawTarget(null)}
        onConfirm={handleConfirmWithdraw}
        variant="danger"
        title="Withdraw Consent"
        subtitle={withdrawTarget ? `${withdrawTarget.label} (${activeUserId})` : undefined}
        description={
          withdrawTarget ? (
            <div className="space-y-3">
              <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-subtle)] p-3 text-xs space-y-1">
                <p>
                  <span className="text-[var(--text-muted)]">User:</span>{' '}
                  <strong className="font-mono text-[var(--text-primary)]">{activeUserId}</strong>
                </p>
                <p>
                  <span className="text-[var(--text-muted)]">Purpose:</span>{' '}
                  <strong className="font-mono text-[var(--text-primary)]">{withdrawTarget.purpose}</strong>
                </p>
                <p className="flex items-center gap-1.5">
                  <span className="text-[var(--text-muted)]">Current status:</span>
                  <Badge tone={statusTone(withdrawTarget.status)} size="xs">{withdrawTarget.status}</Badge>
                </p>
              </div>
              <p className="text-[var(--text-primary)] font-medium">
                Are you sure you want to withdraw this consent? Future processing that depends on this permission
                should be blocked.
              </p>
            </div>
          ) : null
        }
        consequences={[
          'Status transitions to WITHDRAWN with a new version number.',
          'Suppression is logged for configured downstream systems.',
          'The transition is permanently recorded in the HMAC audit chain.',
        ]}
        cancelLabel="Cancel"
        confirmLabel="Confirm Withdrawal"
        loading={submitting}
      />

      {/* Simulate Expiry Confirmation Dialog */}
      <ConfirmDialog
        open={Boolean(expireTarget)}
        onClose={() => setExpireTarget(null)}
        onConfirm={handleConfirmExpire}
        variant="warning"
        title="Simulate Consent Expiry"
        subtitle={expireTarget ? `${expireTarget.label} (${activeUserId})` : undefined}
        description="This demo action backdates the expiry timestamp of this consent record by 1 day so you can verify that the gateway blocks expired consents."
        confirmLabel="Simulate Expiry"
        loading={submitting}
      />

      {/* Consent Detail Side Drawer */}
      <Drawer
        open={Boolean(detailPurpose)}
        onClose={() => setDetailPurpose(null)}
        title={detailPurpose?.label || 'Consent Details'}
        subtitle={detailPurpose ? `${activeUserId} · ${detailPurpose.purpose}` : undefined}
        badge={
          detailPurpose ? (
            <Badge tone={statusTone(detailPurpose.status)} dot>
              {detailPurpose.status}
            </Badge>
          ) : null
        }
        footer={
          detailPurpose ? (
            <>
              <Button variant="secondary" onClick={() => setDetailPurpose(null)}>
                Close
              </Button>
              {detailPurpose.status !== 'GRANTED' && (
                <Button variant="success" leftIcon={<ShieldCheck size={14} />} onClick={() => openGrantModal(detailPurpose)}>
                  Grant
                </Button>
              )}
              {detailPurpose.status !== 'WITHDRAWN' && (
                <Button variant="danger" leftIcon={<ShieldX size={14} />} onClick={() => setWithdrawTarget(detailPurpose)}>
                  Withdraw
                </Button>
              )}
            </>
          ) : null
        }
      >
        {detailPurpose && (
          <>
            <p className="text-xs text-[var(--text-secondary)] leading-relaxed">{detailPurpose.description}</p>

            <div className="grid grid-cols-2 gap-3 text-xs">
              <div className="p-3 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-default)]">
                <p className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] font-semibold">Legal Basis</p>
                <p className="font-semibold text-[var(--text-primary)] mt-1">{detailPurpose.legal_basis}</p>
              </div>
              <div className="p-3 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-default)]">
                <p className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] font-semibold">Version</p>
                <p className="font-mono font-semibold text-[var(--text-primary)] mt-1">v{detailPurpose.version}</p>
              </div>
              <div className="p-3 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-default)]">
                <p className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] font-semibold">Granted At</p>
                <p className="font-mono text-[11px] text-[var(--text-primary)] mt-1">{fmtDate(detailPurpose.granted_at)}</p>
              </div>
              <div className="p-3 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-default)]">
                <p className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] font-semibold">Withdrawn At</p>
                <p className="font-mono text-[11px] text-[var(--text-primary)] mt-1">{fmtDate(detailPurpose.withdrawn_at)}</p>
              </div>
              <div className="p-3 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-default)] col-span-2">
                <p className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] font-semibold">Expiry Timestamp</p>
                <p className="font-mono text-[11px] text-[var(--text-primary)] mt-1">{fmtDate(detailPurpose.expires_at)}</p>
              </div>
            </div>

            <div>
              <p className="text-xs font-semibold text-[var(--text-primary)] mb-2">Permitted Data Fields</p>
              <div className="flex flex-wrap gap-1.5">
                {detailPurpose.fields.map((f) => (
                  <Badge key={f} tone="info" mono>
                    {f}
                  </Badge>
                ))}
              </div>
            </div>

            <div>
              <p className="text-xs font-semibold text-[var(--text-primary)] mb-2">Downstream Systems</p>
              <div className="flex flex-wrap gap-1.5">
                {detailPurpose.downstream_systems.map((sys) => (
                  <Badge key={sys} tone="neutral" mono>
                    {sys}
                  </Badge>
                ))}
              </div>
            </div>

            <div>
              <p className="text-xs font-semibold text-[var(--text-primary)] mb-2">Purpose Audit History</p>
              <div className="space-y-2">
                {(overview?.history || []).filter((h) => h.purpose === detailPurpose.purpose).length === 0 ? (
                  <p className="text-xs text-[var(--text-muted)] italic">No audit transitions recorded for this purpose.</p>
                ) : (
                  (overview?.history || [])
                    .filter((h) => h.purpose === detailPurpose.purpose)
                    .map((h) => (
                      <div
                        key={h.event_id}
                        className="p-3 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-default)] text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-[var(--text-primary)]">
                            {h.previous_status} &rarr; {h.new_status}
                          </span>
                          <span className="font-mono text-[10px] text-[var(--text-muted)]">
                            {h.occurred_at.slice(0, 19).replace('T', ' ')}
                          </span>
                        </div>
                        <p className="text-[11px] font-mono text-[var(--text-secondary)] mt-1">
                          Actor: {h.actor} &middot; {h.event_hash.slice(0, 14)}…
                        </p>
                      </div>
                    ))
                )}
              </div>
            </div>
          </>
        )}
      </Drawer>
    </div>
  );
}
