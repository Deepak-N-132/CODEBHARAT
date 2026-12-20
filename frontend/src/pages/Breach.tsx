import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ShieldAlert,
  Zap,
  RefreshCw,
  Download,
  Lock,
  Unlock,
  CheckCircle2,
  Activity,
  Cpu,
  Search,
  RotateCcw,
  Eye,
  Clock,
  ShieldCheck,
  Bell,
} from 'lucide-react';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  Cell,
} from 'recharts';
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
import {
  CHART_COLORS,
  chartTooltipItemStyle,
  chartTooltipLabelStyle,
  chartTooltipStyle,
} from '../components/dashboard/chartTheme';

interface BreachIncident {
  incident_id: string;
  actor_id: string;
  activity: string;
  table_name: string;
  risk_score: number;
  risk_level: string;
  anomaly_score: number;
  records_accessed: number;
  affected_count: number;
  exposed_fields: string[];
  exposure_scope: string;
  scope_note: string;
  risk_breakdown: { factors?: Record<string, number>; explanation?: string };
  correlated_event_ids: string[];
  reason: string;
  status: string;
  detected_at?: string;
  created_at?: string;
  status_history: Array<{
    old_status: string;
    new_status: string;
    changed_by: string;
    changed_at: string;
    note: string;
  }>;
}

interface BreachSummary {
  total_events: number;
  export_manifests: number;
  contained_actors: number;
  total_incidents: number;
  high_risk: number;
}

interface MLMetrics {
  model: string;
  dataset: string;
  threshold: number;
  precision: number;
  recall: number;
  f1_score: number;
  false_positive_rate: number;
  confusion_matrix: { tp: number; fp: number; fn: number; tn: number };
  mean_normal_score: number;
  mean_anomaly_score: number;
  review_note: string;
}

interface ContainedActor {
  actor_id: string;
  contained_at: string;
  contained_by: string;
  reason: string;
}

function riskTone(level: string): BadgeTone {
  const up = level.toUpperCase();
  if (up === 'HIGH') return 'danger';
  if (up === 'MEDIUM') return 'warning';
  return 'info';
}

function statusTone(st: string): BadgeTone {
  const up = st.toUpperCase();
  if (up === 'RESOLVED') return 'success';
  if (up === 'CONTAINED') return 'navy';
  if (up === 'INVESTIGATING') return 'info';
  if (up === 'FALSE_POSITIVE') return 'neutral';
  return 'danger';
}

const STATUS_OPTIONS = ['OPEN', 'INVESTIGATING', 'CONTAINED', 'RESOLVED', 'FALSE_POSITIVE'] as const;

export default function Breach() {
  const { user } = useAuth();
  const { toast } = useToast();
  const canRespond = user?.role === 'admin' || user?.role === 'responder';

  const [summary, setSummary] = useState<BreachSummary | null>(null);
  const [incidents, setIncidents] = useState<BreachIncident[]>([]);
  const [mlMetrics, setMlMetrics] = useState<MLMetrics | null>(null);
  const [contained, setContained] = useState<ContainedActor[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  // Filters
  const [searchQuery, setSearchQuery] = useState('');
  const [riskFilter, setRiskFilter] = useState('ALL');
  const [statusFilter, setStatusFilter] = useState('ALL');

  // Drawer & Dialogs
  const [selected, setSelected] = useState<BreachIncident | null>(null);
  const [statusModalOpen, setStatusModalOpen] = useState(false);
  const [noticeModalOpen, setNoticeModalOpen] = useState(false);
  const [nextStatus, setNextStatus] = useState<string>('INVESTIGATING');
  const [statusNote, setStatusNote] = useState('');
  const [containActorFlag, setContainActorFlag] = useState(false);
  const [releaseTarget, setReleaseTarget] = useState<ContainedActor | null>(null);

  const loadData = useCallback(async (manual = false) => {
    if (manual) setLoading(true);
    setError('');
    try {
      const [sumRes, incRes, mlRes] = await Promise.all([
        api.get<BreachSummary>('/api/breach/summary'),
        api.get<{ incidents: BreachIncident[] }>('/api/breach/incidents'),
        api.get<MLMetrics>('/api/breach/ml-metrics'),
      ]);
      setSummary(sumRes.data);
      setIncidents(incRes.data.incidents);
      setMlMetrics(mlRes.data);
      if (canRespond) {
        api
          .get<{ contained_actors: ContainedActor[] }>('/api/breach/contained-actors')
          .then((r) => setContained(r.data.contained_actors))
          .catch(() => setContained([]));
      }
      setSelected((prev) =>
        prev ? incRes.data.incidents.find((i) => i.incident_id === prev.incident_id) || null : null
      );
      if (manual) toast('success', 'Intelligence refreshed', `Loaded ${incRes.data.incidents.length} incident(s).`);
    } catch (err) {
      const msg = extractErrorMessage(err, 'Failed to load breach intelligence data.');
      setError(msg);
      if (manual) toast('error', 'Load failed', msg);
    } finally {
      setLoading(false);
    }
  }, [canRespond, toast]);

  useEffect(() => {
    let active = true;
    const init = async () => {
      try {
        const [sumRes, incRes, mlRes] = await Promise.all([
          api.get<BreachSummary>('/api/breach/summary'),
          api.get<{ incidents: BreachIncident[] }>('/api/breach/incidents'),
          api.get<MLMetrics>('/api/breach/ml-metrics'),
        ]);
        if (!active) return;
        setSummary(sumRes.data);
        setIncidents(incRes.data.incidents);
        setMlMetrics(mlRes.data);
        if (canRespond) {
          api
            .get<{ contained_actors: ContainedActor[] }>('/api/breach/contained-actors')
            .then((r) => active && setContained(r.data.contained_actors))
            .catch(() => active && setContained([]));
        }
      } catch (err) {
        if (!active) return;
        setError(extractErrorMessage(err, 'Failed to load breach intelligence data.'));
      } finally {
        if (active) setLoading(false);
      }
    };
    void init();
    return () => {
      active = false;
    };
  }, [canRespond]);

  const counts = useMemo(() => {
    return {
      total: incidents.length,
      high: incidents.filter((i) => i.risk_level.toUpperCase() === 'HIGH').length,
      medium: incidents.filter((i) => i.risk_level.toUpperCase() === 'MEDIUM').length,
      low: incidents.filter((i) => i.risk_level.toUpperCase() === 'LOW').length,
      open: incidents.filter((i) => i.status.toUpperCase() === 'OPEN').length,
      investigating: incidents.filter((i) => i.status.toUpperCase() === 'INVESTIGATING').length,
      resolved: incidents.filter((i) => i.status.toUpperCase() === 'RESOLVED').length,
    };
  }, [incidents]);

  const filteredIncidents = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return incidents.filter((inc) => {
      if (riskFilter !== 'ALL' && inc.risk_level.toUpperCase() !== riskFilter) return false;
      if (statusFilter !== 'ALL' && inc.status.toUpperCase() !== statusFilter) return false;
      if (
        q &&
        !inc.incident_id.toLowerCase().includes(q) &&
        !inc.actor_id.toLowerCase().includes(q) &&
        !inc.activity.toLowerCase().includes(q) &&
        !inc.table_name.toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [incidents, searchQuery, riskFilter, statusFilter]);

  const handleSimulateExport = async () => {
    setBusy(true);
    try {
      const res = await api.post<{ manifest_id: string; records_exported: number; affected_users: number }>(
        '/api/breach/simulate-export',
        { actor_id: 'staff_9', table: 'users', row_limit: 500 }
      );
      toast(
        'warning',
        'Bulk export simulated',
        `Exact manifest ${res.data.manifest_id} captured (${res.data.records_exported} rows, ${res.data.affected_users} users).`
      );
      await loadData(false);
    } catch (err) {
      toast('error', 'Simulation failed', extractErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handleSyncLogs = async () => {
    setBusy(true);
    try {
      const res = await api.post<{ synced_events: number; events_analyzed: number }>('/api/breach/sync-logs');
      toast(
        'success',
        'Access logs synced',
        `Synced ${res.data.synced_events} line(s); analyzed ${res.data.events_analyzed} event(s).`
      );
      await loadData(false);
    } catch (err) {
      toast('error', 'Log sync failed', extractErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const openStatusDialog = (inc: BreachIncident, initialStatus?: string) => {
    setSelected(inc);
    const chosen = initialStatus || inc.status;
    setNextStatus(chosen);
    setContainActorFlag(chosen === 'CONTAINED');
    setStatusNote('');
    setStatusModalOpen(true);
  };

  const handleStatusSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selected) return;
    setBusy(true);
    try {
      const res = await api.put<BreachIncident>(`/api/breach/incidents/${selected.incident_id}/status`, {
        status: nextStatus,
        note: statusNote.trim() || `Updated to ${nextStatus} by ${user?.username}`,
        contain_actor: containActorFlag,
      });
      setSelected(res.data);
      setStatusModalOpen(false);
      toast(
        'success',
        'Incident updated',
        `${selected.incident_id} moved to ${nextStatus}${containActorFlag ? ' (actor contained)' : ''}.`
      );
      await loadData(false);
    } catch (err) {
      toast('error', 'Update failed', extractErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmRelease = async () => {
    if (!releaseTarget) return;
    setBusy(true);
    try {
      await api.post(`/api/breach/contained-actors/${encodeURIComponent(releaseTarget.actor_id)}/release`);
      toast('success', 'Actor released', `Containment lifted for ${releaseTarget.actor_id}.`);
      setReleaseTarget(null);
      await loadData(false);
    } catch (err) {
      toast('error', 'Release failed', extractErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const downloadIncidentJson = (inc: BreachIncident) => {
    const blob = new Blob([JSON.stringify(inc, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${inc.incident_id}-report.json`;
    a.click();
    URL.revokeObjectURL(url);
    toast('success', 'Report exported', `${inc.incident_id}-report.json downloaded.`);
  };

  const factorChartData = selected?.risk_breakdown?.factors
    ? Object.entries(selected.risk_breakdown.factors).map(([k, v]) => ({
        factor: k.replace('_score', '').replaceAll('_', ' '),
        score: Math.round(v * 100),
      }))
    : [];

  const severityChartData = [
    { name: 'High', count: counts.high, fill: CHART_COLORS.danger },
    { name: 'Medium', count: counts.medium, fill: CHART_COLORS.warning },
    { name: 'Low', count: counts.low, fill: CHART_COLORS.cyan },
  ];

  const hasFilters = Boolean(searchQuery.trim()) || riskFilter !== 'ALL' || statusFilter !== 'ALL';

  return (
    <div className="space-y-6">
      <PageHeader
        title="Breach Intelligence"
        description="Monitor suspicious access activity and investigate potential security incidents."
        actions={
          <>
            <Button variant="secondary" leftIcon={<RefreshCw size={14} />} onClick={() => void loadData(true)}>
              Refresh
            </Button>
            {canRespond && (
              <>
                <Button variant="secondary" loading={busy} leftIcon={<Activity size={14} />} onClick={() => void handleSyncLogs()}>
                  Sync Logs
                </Button>
                <Button variant="danger" loading={busy} leftIcon={<Zap size={14} />} onClick={() => void handleSimulateExport()}>
                  Simulate Bulk Export
                </Button>
              </>
            )}
          </>
        }
      />

      {error && <ErrorState message={error} onRetry={() => void loadData(true)} />}

      {/* Incident KPI Grid — 4 balanced severity cards + 3 status cards */}
      <div className="space-y-3">
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <StatCard
            compact
            label="Total Incidents"
            value={counts.total}
            description="All detected incidents"
            icon={<AlertTriangle size={16} />}
            accent="navy"
            active={riskFilter === 'ALL' && statusFilter === 'ALL'}
            onClick={() => {
              setRiskFilter('ALL');
              setStatusFilter('ALL');
            }}
          />
          <StatCard
            compact
            label="High Severity"
            value={counts.high}
            description="Priority investigation"
            icon={<ShieldAlert size={16} />}
            accent="danger"
            active={riskFilter === 'HIGH'}
            onClick={() => setRiskFilter((r) => (r === 'HIGH' ? 'ALL' : 'HIGH'))}
          />
          <StatCard
            compact
            label="Medium Severity"
            value={counts.medium}
            description="Elevated risk signals"
            icon={<AlertTriangle size={16} />}
            accent="warning"
            active={riskFilter === 'MEDIUM'}
            onClick={() => setRiskFilter((r) => (r === 'MEDIUM' ? 'ALL' : 'MEDIUM'))}
          />
          <StatCard
            compact
            label="Low Severity"
            value={counts.low}
            description="Routine review items"
            icon={<ShieldCheck size={16} />}
            accent="cyan"
            active={riskFilter === 'LOW'}
            onClick={() => setRiskFilter((r) => (r === 'LOW' ? 'ALL' : 'LOW'))}
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <StatCard
            compact
            label="Open"
            value={counts.open}
            description="Awaiting triage"
            icon={<Activity size={16} />}
            accent="danger"
            active={statusFilter === 'OPEN'}
            onClick={() => setStatusFilter((s) => (s === 'OPEN' ? 'ALL' : 'OPEN'))}
          />
          <StatCard
            compact
            label="Investigating"
            value={counts.investigating}
            description="Active review in progress"
            icon={<Search size={16} />}
            accent="cyan"
            active={statusFilter === 'INVESTIGATING'}
            onClick={() => setStatusFilter((s) => (s === 'INVESTIGATING' ? 'ALL' : 'INVESTIGATING'))}
          />
          <StatCard
            compact
            label="Resolved"
            value={counts.resolved}
            description="Closed after verification"
            icon={<CheckCircle2 size={16} />}
            accent="success"
            active={statusFilter === 'RESOLVED'}
            onClick={() => setStatusFilter((s) => (s === 'RESOLVED' ? 'ALL' : 'RESOLVED'))}
          />
        </div>
      </div>

      {/* ML Metrics + Severity Distribution */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {mlMetrics && (
          <div className="cg-card rounded-2xl p-5 lg:col-span-2 space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="flex items-start gap-2.5">
                <div className="p-2 rounded-xl bg-cyan-50 dark:bg-cyan-500/15 text-[#0891B2] dark:text-cyan-300">
                  <Cpu size={18} />
                </div>
                <div>
                  <h2 className="text-sm font-bold text-[var(--text-primary)]">
                    Isolation Forest ML Evaluation
                  </h2>
                  <p className="text-xs text-[var(--text-secondary)]">
                    {mlMetrics.model} &middot; {mlMetrics.dataset}
                  </p>
                </div>
              </div>
              <Badge tone="info" mono>threshold={mlMetrics.threshold}</Badge>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              {[
                { label: 'Precision', value: mlMetrics.precision, color: '#06B6D4' },
                { label: 'Recall', value: mlMetrics.recall, color: '#16A34A' },
                { label: 'F1 Score', value: mlMetrics.f1_score, color: '#14B8A6' },
                { label: 'False Positive Rate', value: mlMetrics.false_positive_rate, color: '#F59E0B' },
              ].map((m) => (
                <div
                  key={m.label}
                  className="rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-default)] p-3.5"
                >
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                    {m.label}
                  </p>
                  <p className="text-2xl font-bold text-[var(--text-primary)] mt-1 tabular-nums">
                    {(m.value * 100).toFixed(1)}%
                  </p>
                  <div className="mt-2 h-1.5 rounded-full bg-black/5 dark:bg-white/10 overflow-hidden">
                    <div
                      className="h-full rounded-full transition-all duration-500"
                      style={{ width: `${Math.min(100, m.value * 100)}%`, backgroundColor: m.color }}
                    />
                  </div>
                </div>
              ))}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--text-secondary)] pt-1 border-t border-[var(--border-subtle)]">
              <span className="font-mono">
                TP={mlMetrics.confusion_matrix.tp} &middot; FP={mlMetrics.confusion_matrix.fp} &middot; FN=
                {mlMetrics.confusion_matrix.fn} &middot; TN={mlMetrics.confusion_matrix.tn}
              </span>
              {summary && (
                <span>
                  {summary.total_events} events analyzed &middot; {summary.export_manifests} exact manifest(s) &middot;{' '}
                  {summary.contained_actors} contained actor(s)
                </span>
              )}
            </div>
          </div>
        )}

        <div className="cg-card rounded-2xl p-5 flex flex-col">
          <div className="mb-3">
            <h2 className="text-sm font-bold text-[var(--text-primary)]">Severity Distribution</h2>
            <p className="text-xs text-[var(--text-secondary)]">Detected incidents by risk level</p>
          </div>
          {incidents.length > 0 ? (
            <div className="h-44 flex-1">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={severityChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" vertical={false} />
                  <XAxis dataKey="name" tick={{ fontSize: 11, fill: 'var(--chart-text)' }} axisLine={false} tickLine={false} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: 'var(--chart-text)' }} axisLine={false} tickLine={false} />
                  <Tooltip contentStyle={chartTooltipStyle} itemStyle={chartTooltipItemStyle} />
                  <Bar dataKey="count" name="Incidents" radius={[6, 6, 0, 0]} maxBarSize={44}>
                    {severityChartData.map((entry) => (
                      <Cell key={entry.name} fill={entry.fill} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <EmptyState compact title="No incidents yet" description="Simulate a bulk export or sync logs to populate." />
          )}
        </div>
      </div>

      {/* Filter Bar */}
      <div className="cg-card rounded-2xl p-4 flex flex-col sm:flex-row sm:items-center gap-3">
        <div className="relative flex-1">
          <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--text-muted)]" />
          <input
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search incident ID, staff/actor ID, activity, or table..."
            aria-label="Search incidents"
            className="cg-input w-full rounded-lg pl-9 pr-3 py-2 text-xs"
          />
        </div>
        <select value={riskFilter} onChange={(e) => setRiskFilter(e.target.value)} aria-label="Filter by risk level" className="cg-input rounded-lg px-3 py-2 text-xs">
          <option value="ALL">All Severities</option>
          <option value="HIGH">HIGH</option>
          <option value="MEDIUM">MEDIUM</option>
          <option value="LOW">LOW</option>
        </select>
        <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} aria-label="Filter by incident status" className="cg-input rounded-lg px-3 py-2 text-xs">
          <option value="ALL">All Statuses</option>
          {STATUS_OPTIONS.map((st) => (
            <option key={st} value={st}>{st}</option>
          ))}
        </select>
        {hasFilters && (
          <Button
            variant="ghost"
            size="sm"
            leftIcon={<RotateCcw size={13} />}
            onClick={() => {
              setSearchQuery('');
              setRiskFilter('ALL');
              setStatusFilter('ALL');
            }}
          >
            Clear
          </Button>
        )}
      </div>

      {/* Incidents Table */}
      <div className="cg-card rounded-2xl overflow-hidden">
        <div className="px-5 py-4 border-b border-[var(--border-subtle)]">
          <h2 className="text-sm font-bold text-[var(--text-primary)]">
            Correlated Security Incidents ({filteredIncidents.length})
          </h2>
        </div>

        {loading ? (
          <TableSkeleton rows={4} />
        ) : filteredIncidents.length === 0 ? (
          <EmptyState
            icon={<ShieldCheck size={24} />}
            title={hasFilters ? 'No matching incidents' : 'No security incidents detected'}
            description={
              hasFilters
                ? 'Clear your filters to inspect all detected incidents.'
                : 'Use Sync Logs or Simulate Bulk Export (responder/admin) to analyze suspicious access.'
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[var(--bg-subtle)] text-[var(--text-secondary)] uppercase tracking-wider text-[11px] border-b border-[var(--border-default)]">
                <tr>
                  <th className="px-4 py-3 font-semibold">Incident ID</th>
                  <th className="px-4 py-3 font-semibold">Staff ID</th>
                  <th className="px-4 py-3 font-semibold">Activity</th>
                  <th className="px-4 py-3 font-semibold">Risk Level</th>
                  <th className="px-4 py-3 font-semibold">Affected Scope</th>
                  <th className="px-4 py-3 font-semibold">Evidence</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {filteredIncidents.map((inc) => (
                  <tr
                    key={inc.incident_id}
                    onClick={() => setSelected(inc)}
                    className="hover:bg-[var(--bg-subtle)]/60 transition-colors cursor-pointer"
                  >
                    <td className="px-4 py-3.5 font-mono font-semibold text-[var(--text-primary)] whitespace-nowrap">
                      {inc.incident_id}
                    </td>
                    <td className="px-4 py-3.5 font-mono text-[var(--text-secondary)] whitespace-nowrap">
                      {inc.actor_id}
                    </td>
                    <td className="px-4 py-3.5">
                      <p className="font-semibold text-[var(--text-primary)]">{inc.activity}</p>
                      <p className="text-[11px] text-[var(--text-muted)] font-mono mt-0.5">{inc.table_name}</p>
                    </td>
                    <td className="px-4 py-3.5">
                      <Badge tone={riskTone(inc.risk_level)} dot>
                        {inc.risk_level} &middot; {inc.risk_score}/100
                      </Badge>
                    </td>
                    <td className="px-4 py-3.5 text-[var(--text-secondary)] tabular-nums whitespace-nowrap">
                      {inc.records_accessed} rows / {inc.affected_count} users
                    </td>
                    <td className="px-4 py-3.5">
                      <Badge
                        size="xs"
                        tone={inc.exposure_scope === 'VERIFIED_EXPORT_MANIFEST' ? 'success' : 'neutral'}
                      >
                        {inc.exposure_scope === 'VERIFIED_EXPORT_MANIFEST' ? 'Exact Manifest' : 'Estimate'}
                      </Badge>
                    </td>
                    <td className="px-4 py-3.5">
                      <Badge tone={statusTone(inc.status)} size="xs">
                        {inc.status}
                      </Badge>
                    </td>
                    <td className="px-4 py-3.5" onClick={(e) => e.stopPropagation()}>
                      <div className="flex items-center justify-end gap-1.5">
                        <Button size="xs" variant="ghost" leftIcon={<Eye size={13} />} onClick={() => setSelected(inc)}>
                          Inspect
                        </Button>
                        {canRespond && (
                          <Button size="xs" variant="secondary" onClick={() => openStatusDialog(inc)}>
                            Update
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

      {/* Contained Actors */}
      {canRespond && contained.length > 0 && (
        <div className="cg-card rounded-2xl p-5 space-y-3">
          <h3 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
            <Lock size={15} className="text-[#EF4444]" /> Contained Actors ({contained.length})
          </h3>
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {contained.map((a) => (
              <div
                key={a.actor_id}
                className="rounded-xl border border-red-200 bg-red-50/70 dark:bg-red-500/10 dark:border-red-500/30 p-3.5 flex items-center justify-between gap-3 text-xs"
              >
                <div className="min-w-0">
                  <p className="font-mono font-bold text-[var(--text-primary)]">{a.actor_id}</p>
                  <p className="text-[11px] text-[var(--text-secondary)] mt-0.5 truncate">{a.reason}</p>
                </div>
                <Button size="xs" variant="secondary" leftIcon={<Unlock size={12} />} onClick={() => setReleaseTarget(a)}>
                  Release
                </Button>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Incident Details Side Drawer */}
      <Drawer
        open={Boolean(selected)}
        onClose={() => setSelected(null)}
        size="xl"
        title={selected ? `${selected.incident_id}` : 'Incident Details'}
        subtitle={selected ? `${selected.activity} · Actor ${selected.actor_id}` : undefined}
        badge={
          selected ? (
            <div className="flex items-center gap-1.5">
              <Badge tone={riskTone(selected.risk_level)} dot>{selected.risk_level}</Badge>
              <Badge tone={statusTone(selected.status)}>{selected.status}</Badge>
            </div>
          ) : null
        }
        footer={
          selected ? (
            <>
              <Button variant="secondary" leftIcon={<Bell size={14} />} onClick={() => setNoticeModalOpen(true)}>
                Preview Notice
              </Button>
              <Button variant="secondary" leftIcon={<Download size={14} />} onClick={() => downloadIncidentJson(selected)}>
                Export JSON
              </Button>
              {canRespond && (
                <Button variant="cyan" onClick={() => openStatusDialog(selected)}>
                  Update Status
                </Button>
              )}
            </>
          ) : null
        }
      >
        {selected && (
          <>
            <div className="flex items-center justify-between gap-2 text-xs">
              <span className="text-[var(--text-secondary)]">Unique Incident ID</span>
              <div className="inline-flex items-center gap-1 font-mono font-semibold text-[var(--text-primary)]">
                {selected.incident_id}
                <CopyButton value={selected.incident_id} />
              </div>
            </div>

            {/* Detection Reason */}
            <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-subtle)] p-4 text-xs space-y-1.5">
              <p className="font-bold text-[var(--text-primary)]">Detection Reason</p>
              <p className="text-[var(--text-secondary)] leading-relaxed">{selected.reason}</p>
              <p className="font-mono text-[11px] text-[var(--text-muted)] pt-1">
                ML anomaly score: {selected.anomaly_score.toFixed(3)} &middot; Correlated events:{' '}
                {selected.correlated_event_ids.length}
              </p>
            </div>

            {/* Source Evidence distinction */}
            <div
              className={`rounded-xl border p-4 text-xs space-y-1.5 ${
                selected.exposure_scope === 'VERIFIED_EXPORT_MANIFEST'
                  ? 'border-emerald-200 bg-emerald-50/70 dark:bg-emerald-500/10 dark:border-emerald-500/30'
                  : 'border-amber-200 bg-amber-50/70 dark:bg-amber-500/10 dark:border-amber-500/30'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <p className="font-bold text-[var(--text-primary)]">Exposure Evidence Scope</p>
                <Badge size="xs" tone={selected.exposure_scope === 'VERIFIED_EXPORT_MANIFEST' ? 'success' : 'warning'}>
                  {selected.exposure_scope === 'VERIFIED_EXPORT_MANIFEST' ? 'Exact Manifest' : 'Potential Exposure Estimate'}
                </Badge>
              </div>
              <p className="text-[var(--text-secondary)] leading-relaxed">{selected.scope_note}</p>
              <p className="text-[var(--text-primary)] pt-1">
                Affected users: <strong>{selected.affected_count}</strong> &middot; Rows accessed:{' '}
                <strong>{selected.records_accessed}</strong>
              </p>
            </div>

            {/* Exposed Fields */}
            <div>
              <p className="text-xs font-bold text-[var(--text-primary)] mb-2">Exposed Fields</p>
              <div className="flex flex-wrap gap-1.5">
                {selected.exposed_fields.map((f) => (
                  <Badge key={f} tone="danger" mono size="xs">
                    {f}
                  </Badge>
                ))}
              </div>
            </div>

            {/* Explainable Risk Factors Chart */}
            {factorChartData.length > 0 && (
              <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-card)] p-4">
                <p className="text-xs font-bold text-[var(--text-primary)] mb-0.5">Weighted Risk Factors</p>
                {selected.risk_breakdown?.explanation && (
                  <p className="text-[11px] text-[var(--text-secondary)] mb-3">{selected.risk_breakdown.explanation}</p>
                )}
                <div className="h-44">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={factorChartData} margin={{ top: 8, right: 8, left: -16, bottom: 4 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" vertical={false} />
                      <XAxis dataKey="factor" tick={{ fontSize: 10, fill: 'var(--chart-text)' }} axisLine={false} tickLine={false} interval={0} />
                      <YAxis domain={[0, 100]} tick={{ fontSize: 10, fill: 'var(--chart-text)' }} axisLine={false} tickLine={false} />
                      <Tooltip
                        contentStyle={chartTooltipStyle}
                        labelStyle={chartTooltipLabelStyle}
                        itemStyle={chartTooltipItemStyle}
                      />
                      <Bar dataKey="score" name="Contribution %" fill={CHART_COLORS.warning} radius={[6, 6, 0, 0]} maxBarSize={36} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}

            {/* Status Change Timeline */}
            <div>
              <p className="text-xs font-bold text-[var(--text-primary)] mb-2.5 flex items-center gap-1.5">
                <Clock size={14} className="text-[#06B6D4]" /> Investigation Timeline
              </p>
              {selected.status_history && selected.status_history.length > 0 ? (
                <div className="space-y-2">
                  {selected.status_history.map((h, i) => (
                    <div
                      key={i}
                      className="p-3 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-default)] text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-[var(--text-primary)]">
                          {h.old_status} &rarr; {h.new_status}
                        </span>
                        <span className="font-mono text-[10px] text-[var(--text-muted)]">
                          {h.changed_at.slice(0, 19).replace('T', ' ')}
                        </span>
                      </div>
                      <p className="text-[11px] text-[var(--text-secondary)] mt-1">
                        {h.note} <span className="font-mono text-[var(--text-muted)]">&middot; by {h.changed_by}</span>
                      </p>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-[var(--text-muted)] italic">No status transitions recorded yet.</p>
              )}
            </div>
          </>
        )}
      </Drawer>

      {/* Status Update Dialog */}
      <Modal
        open={statusModalOpen}
        onClose={() => !busy && setStatusModalOpen(false)}
        closeOnOverlayClick={!busy}
        size="sm"
        title="Update Incident Status"
        subtitle={selected ? `${selected.incident_id} · Current: ${selected.status}` : undefined}
        footer={
          <>
            <Button variant="secondary" disabled={busy} onClick={() => setStatusModalOpen(false)}>
              Cancel
            </Button>
            <Button variant="cyan" loading={busy} type="submit" form="incident-status-form">
              Save Status
            </Button>
          </>
        }
      >
        <form id="incident-status-form" onSubmit={handleStatusSubmit} className="space-y-4">
          <div>
            <label htmlFor="incident-next-status" className="block text-xs font-semibold text-[var(--text-primary)] mb-1">
              Target Status
            </label>
            <select
              id="incident-next-status"
              value={nextStatus}
              onChange={(e) => {
                setNextStatus(e.target.value);
                if (e.target.value === 'CONTAINED') setContainActorFlag(true);
              }}
              className="cg-input w-full rounded-lg px-3 py-2 text-xs font-semibold"
            >
              {STATUS_OPTIONS.map((st) => (
                <option key={st} value={st}>
                  {st}
                </option>
              ))}
            </select>
          </div>

          <label className="flex items-start gap-2.5 p-3 rounded-xl border border-[var(--border-default)] bg-[var(--bg-subtle)] cursor-pointer">
            <input
              type="checkbox"
              checked={containActorFlag}
              onChange={(e) => setContainActorFlag(e.target.checked)}
              className="mt-1 h-4 w-4 accent-[#EF4444] shrink-0"
            />
            <span className="text-xs">
              <strong className="text-[var(--text-primary)] block">Contain actor ({selected?.actor_id})</strong>
              <span className="text-[var(--text-secondary)]">Freeze actor account in the governance containment registry.</span>
            </span>
          </label>

          <div>
            <label htmlFor="incident-note" className="block text-xs font-semibold text-[var(--text-primary)] mb-1">
              Investigation Note
            </label>
            <textarea
              id="incident-note"
              rows={3}
              value={statusNote}
              onChange={(e) => setStatusNote(e.target.value)}
              placeholder="Document investigation findings or containment reason..."
              className="cg-input w-full rounded-lg px-3 py-2 text-xs resize-none"
            />
          </div>
        </form>
      </Modal>

      {/* Release Actor Confirmation Dialog */}
      <ConfirmDialog
        open={Boolean(releaseTarget)}
        onClose={() => setReleaseTarget(null)}
        onConfirm={handleConfirmRelease}
        variant="warning"
        title="Release Contained Actor"
        subtitle={releaseTarget?.actor_id}
        description="Lifting containment restores this actor in the breach registry. This action is permanently recorded in the audit chain."
        confirmLabel="Confirm Release"
        loading={busy}
      />

      {/* Incident Notice Draft Preview Modal (never auto-sent) */}
      <Modal
        open={noticeModalOpen && Boolean(selected)}
        onClose={() => setNoticeModalOpen(false)}
        size="lg"
        title="Incident Notice Draft Preview"
        subtitle={selected ? `${selected.incident_id} · Draft only (not sent automatically)` : undefined}
        icon={
          <div className="p-2 rounded-xl bg-amber-50 border border-amber-200 text-[#D97706] dark:bg-amber-500/15 dark:border-amber-500/30">
            <Bell size={19} />
          </div>
        }
        footer={
          selected ? (
            <>
              <CopyButton
                value={`Subject: Security Incident Notice — ${selected.incident_id}\n\nWe detected unusual access activity (${selected.activity}) affecting the ${selected.table_name} store.\n\nRisk Level: ${selected.risk_level} (${selected.risk_score}/100)\nCurrent Status: ${selected.status}\nAffected Scope: ${selected.records_accessed} rows / ${selected.affected_count} user(s)\nEvidence Type: ${selected.exposure_scope === 'VERIFIED_EXPORT_MANIFEST' ? 'Verified Export Manifest (exact)' : 'Potential Exposure Estimate'}\nFields Potentially Involved: ${selected.exposed_fields.join(', ')}\n\nNote: ${selected.scope_note}\n\n[DRAFT PREVIEW ONLY — Review by security & legal before external delivery.]`}
                label="Copy Draft"
              />
              <Button
                variant="secondary"
                leftIcon={<Download size={14} />}
                onClick={() => {
                  const text = `Subject: Security Incident Notice — ${selected.incident_id}\n\nWe detected unusual access activity (${selected.activity}) affecting the ${selected.table_name} store.\n\nRisk Level: ${selected.risk_level} (${selected.risk_score}/100)\nCurrent Status: ${selected.status}\nAffected Scope: ${selected.records_accessed} rows / ${selected.affected_count} user(s)\nEvidence Type: ${selected.exposure_scope === 'VERIFIED_EXPORT_MANIFEST' ? 'Verified Export Manifest (exact)' : 'Potential Exposure Estimate'}\nFields Potentially Involved: ${selected.exposed_fields.join(', ')}\n\nNote: ${selected.scope_note}\n\n[DRAFT PREVIEW ONLY — Review by security & legal before external delivery.]\n`;
                  const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
                  const url = URL.createObjectURL(blob);
                  const a = document.createElement('a');
                  a.href = url;
                  a.download = `${selected.incident_id}-notice-draft.txt`;
                  a.click();
                  URL.revokeObjectURL(url);
                  toast('success', 'Draft downloaded', `${selected.incident_id}-notice-draft.txt saved.`);
                }}
              >
                Download .txt
              </Button>
              <Button variant="primary" onClick={() => setNoticeModalOpen(false)}>
                Close
              </Button>
            </>
          ) : null
        }
      >
        {selected && (
          <div className="space-y-4 text-xs">
            <div className="rounded-xl border border-amber-200 bg-amber-50/75 dark:bg-amber-500/10 dark:border-amber-500/30 p-3 text-amber-900 dark:text-amber-200">
              <strong>Preview only:</strong> This prototype does not automatically email or SMS users. Use this draft
              for human review before any external notification.
            </div>
            <pre className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-subtle)] p-4 text-xs font-sans whitespace-pre-wrap leading-relaxed text-[var(--text-primary)]">
{`Subject: Security Incident Notice — ${selected.incident_id}

We detected unusual access activity (${selected.activity}) affecting the ${selected.table_name} store.

Risk Level: ${selected.risk_level} (${selected.risk_score}/100)
Current Status: ${selected.status}
Affected Scope: ${selected.records_accessed} rows / ${selected.affected_count} user(s)
Evidence Type: ${selected.exposure_scope === 'VERIFIED_EXPORT_MANIFEST' ? 'Verified Export Manifest (exact)' : 'Potential Exposure Estimate'}
Fields Potentially Involved: ${selected.exposed_fields.join(', ')}

Note: ${selected.scope_note}`}
            </pre>
          </div>
        )}
      </Modal>
    </div>
  );
}
