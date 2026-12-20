import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ShieldCheck,
  ShieldX,
  Database,
  AlertTriangle,
  ClipboardCheck,
  RefreshCw,
  Activity,
  CheckCircle2,
  XCircle,
  Calendar,
  ArrowRight,
  Layers,
  FileCheck2,
  ShieldAlert,
  Clock,
} from 'lucide-react';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  Legend,
  PieChart,
  Pie,
  Cell,
} from 'recharts';
import { api, extractErrorMessage } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { Badge, Button, EmptyState, ErrorState, PageHeader, StatCard } from '../components/ui';
import { DashboardSkeleton } from '../components/Skeleton';
import {
  CHART_COLORS,
  chartTooltipItemStyle,
  chartTooltipLabelStyle,
  chartTooltipStyle,
} from '../components/dashboard/chartTheme';

interface DashboardSummary {
  role: string;
  subject_id?: string;
  consent: {
    granted_records: number;
    withdrawn_records: number;
    total_users?: number;
    by_purpose: Record<string, { GRANTED: number; WITHDRAWN: number }>;
  };
  erasure: { total: number; pending: number; completed: number; blocked?: number };
  breach: {
    total_events: number;
    anomalous_events: number;
    export_manifests: number;
    contained_actors: number;
    total_incidents: number;
    high_risk: number;
    open: number;
  } | null;
  inventory?: {
    total_sources: number;
    total_records_scanned: number;
    pii_types: { pii_type: string; source_count: number }[];
  };
  audit: {
    valid: boolean;
    algorithm: string;
    total_events: number;
    verified_events: number;
    latest_hash: string | null;
  };
}

interface ActivityEvent {
  event_id: string;
  event_type: string;
  occurred_at: string;
  actor_id: string;
  subject_id: string | null;
  action: string;
  outcome: string;
  resource: string;
}

interface IncidentLite {
  incident_id: string;
  actor_id?: string;
  activity?: string;
  risk_score?: number;
  risk_level: string;
  status: string;
}

interface ErasureLite {
  request_id: string;
  user_id: string;
  status: string;
  requested_at: string;
  preview?: { locations?: unknown[] } | null;
}

function formatOutcomeTone(outcome: string) {
  if (['SUCCESS', 'ALLOW', 'VERIFIED'].includes(outcome)) return 'success' as const;
  if (['DENY', 'INCIDENT_TRIGGERED', 'EXPIRED', 'TAMPERED_TEST'].includes(outcome)) return 'danger' as const;
  if (['PARTIAL_EXCEPTION', 'PREVIEWED', 'WARNING'].includes(outcome)) return 'warning' as const;
  return 'info' as const;
}

function activityIcon(eventType: string) {
  if (eventType.includes('CONSENT_WITHDRAW')) return { Icon: ShieldX, cls: 'bg-red-50 text-[#EF4444] dark:bg-red-500/15' };
  if (eventType.includes('CONSENT')) return { Icon: ShieldCheck, cls: 'bg-emerald-50 text-[#16A34A] dark:bg-emerald-500/15' };
  if (eventType.includes('ERASURE')) return { Icon: Database, cls: 'bg-cyan-50 text-[#0891B2] dark:bg-cyan-500/15' };
  if (eventType.includes('INCIDENT') || eventType.includes('BREACH') || eventType.includes('EXPORT'))
    return { Icon: AlertTriangle, cls: 'bg-amber-50 text-[#D97706] dark:bg-amber-500/15' };
  if (eventType.includes('AUDIT') || eventType.includes('TAMPER'))
    return { Icon: ClipboardCheck, cls: 'bg-teal-50 text-[#0F766E] dark:bg-teal-500/15' };
  return { Icon: Activity, cls: 'bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300' };
}

export default function Dashboard() {
  const { user } = useAuth();
  const { toast } = useToast();
  const isStaff = user?.role !== 'customer';

  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [activity, setActivity] = useState<ActivityEvent[]>([]);
  const [incidents, setIncidents] = useState<IncidentLite[]>([]);
  const [erasureRequests, setErasureRequests] = useState<ErasureLite[]>([]);
  const [autoLive, setAutoLive] = useState(true);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');

  const fetchDashboard = useCallback(async (manual = false) => {
    if (manual) setRefreshing(true);
    setError('');
    try {
      const [sumRes, actRes, incRes, erRes] = await Promise.all([
        api.get<DashboardSummary>('/api/dashboard/summary'),
        api.get<{ activity: ActivityEvent[] }>('/api/dashboard/activity?limit=4'),
        isStaff ? api.get<{ incidents: IncidentLite[] }>('/api/breach/incidents').catch(() => null) : Promise.resolve(null),
        api.get<{ requests: ErasureLite[] }>('/api/erasure/requests').catch(() => null),
      ]);
      setSummary(sumRes.data);
      setActivity(actRes.data.activity);
      setIncidents(incRes?.data?.incidents || []);
      setErasureRequests(erRes?.data?.requests || []);
      if (manual) toast('success', 'Dashboard refreshed', 'Latest telemetry synced from backend.');
    } catch (err) {
      const msg = extractErrorMessage(err, 'Failed to load dashboard telemetry.');
      setError(msg);
      if (manual) toast('error', 'Refresh failed', msg);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [isStaff, toast]);

  useEffect(() => {
    let active = true;
    const init = async () => {
      try {
        const [sumRes, actRes, incRes, erRes] = await Promise.all([
          api.get<DashboardSummary>('/api/dashboard/summary'),
          api.get<{ activity: ActivityEvent[] }>('/api/dashboard/activity?limit=4'),
          isStaff ? api.get<{ incidents: IncidentLite[] }>('/api/breach/incidents').catch(() => null) : Promise.resolve(null),
          api.get<{ requests: ErasureLite[] }>('/api/erasure/requests').catch(() => null),
        ]);
        if (!active) return;
        setSummary(sumRes.data);
        setActivity(actRes.data.activity);
        setIncidents(incRes?.data?.incidents || []);
        setErasureRequests(erRes?.data?.requests || []);
      } catch (err) {
        if (!active) return;
        setError(extractErrorMessage(err, 'Failed to load dashboard telemetry.'));
      } finally {
        if (active) setLoading(false);
      }
    };
    void init();
    return () => {
      active = false;
    };
  }, [isStaff]);

  useEffect(() => {
    if (!autoLive) return;
    const id = window.setInterval(() => {
      void fetchDashboard(false);
    }, 15000);
    return () => window.clearInterval(id);
  }, [autoLive, fetchDashboard]);

  const [todayFormatted] = useState(() =>
    new Intl.DateTimeFormat('en-IN', {
      weekday: 'short',
      day: 'numeric',
      month: 'short',
      year: 'numeric',
    }).format(new Date())
  );

  const totalConsentRecords = summary
    ? summary.consent.granted_records + summary.consent.withdrawn_records
    : 0;

  const consentStatusPie = summary
    ? [
        { name: 'Granted', value: summary.consent.granted_records, color: CHART_COLORS.success },
        { name: 'Withdrawn', value: summary.consent.withdrawn_records, color: CHART_COLORS.danger },
      ].filter((d) => d.value > 0)
    : [];

  const consentByPurpose = summary
    ? Object.entries(summary.consent.by_purpose).map(([purpose, counts]) => ({
        purpose: purpose.replaceAll('_', ' '),
        Granted: counts.GRANTED,
        Withdrawn: counts.WITHDRAWN,
      }))
    : [];

  const erasureDistribution = summary
    ? [
        { name: 'Completed', value: summary.erasure.completed, color: CHART_COLORS.teal },
        { name: 'Pending', value: summary.erasure.pending, color: CHART_COLORS.warning },
        ...(summary.erasure.blocked ? [{ name: 'Blocked / Review', value: summary.erasure.blocked, color: CHART_COLORS.danger }] : []),
      ].filter((d) => d.value > 0)
    : [];

  const incidentSeverityData = (() => {
    const counts = { HIGH: 0, MEDIUM: 0, LOW: 0 };
    incidents.forEach((inc) => {
      const key = (inc.risk_level || '').toUpperCase();
      if (key === 'HIGH') counts.HIGH += 1;
      else if (key === 'MEDIUM') counts.MEDIUM += 1;
      else counts.LOW += 1;
    });
    return [
      { level: 'High', count: counts.HIGH, fill: CHART_COLORS.danger },
      { level: 'Medium', count: counts.MEDIUM, fill: CHART_COLORS.warning },
      { level: 'Low', count: counts.LOW, fill: CHART_COLORS.cyan },
    ];
  })();

  const piiChartData = summary?.inventory?.pii_types.slice(0, 7) || [];

  const quickActions = [
    {
      title: 'Manage Consent',
      desc: 'Review, grant, or withdraw purpose-level permissions',
      to: '/consent',
      icon: ShieldCheck,
      accent: 'text-[#0891B2] bg-cyan-50 dark:bg-cyan-500/15 dark:text-cyan-300',
    },
    {
      title: 'Create Erasure Request',
      desc: 'Discover personal data and review retention rules',
      to: '/erasure',
      icon: Database,
      accent: 'text-[#0F766E] bg-teal-50 dark:bg-teal-500/15 dark:text-teal-300',
    },
    ...(isStaff
      ? [
          {
            title: 'View Security Incidents',
            desc: 'Investigate anomalies and exact export manifests',
            to: '/breach',
            icon: AlertTriangle,
            accent: 'text-[#D97706] bg-amber-50 dark:bg-amber-500/15 dark:text-amber-300',
          },
        ]
      : [
          {
            title: 'Trace Data Lineage',
            desc: 'See where your personal records are stored',
            to: '/lineage',
            icon: Layers,
            accent: 'text-[#0F766E] bg-teal-50 dark:bg-teal-500/15 dark:text-teal-300',
          },
        ]),
    {
      title: 'Verify Audit History',
      desc: 'Inspect and verify the HMAC-SHA256 hash chain',
      to: '/audit-logs',
      icon: FileCheck2,
      accent: 'text-[#15803D] bg-emerald-50 dark:bg-emerald-500/15 dark:text-emerald-300',
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title="Privacy Governance Overview"
        description="Trace consent withdrawals across known data destinations, review erasure receipts, and monitor security incidents."
        meta={
          <>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium bg-[var(--bg-card)] border border-[var(--border-default)] text-[var(--text-secondary)]">
              <Calendar size={12} className="text-[#06B6D4]" />
              {todayFormatted}
            </span>
            {user && (
              <Badge tone="info">Signed in as {user.display_name}</Badge>
            )}
          </>
        }
        actions={
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setAutoLive((v) => !v)}
              title="Toggle 15s live polling"
              className={`inline-flex items-center gap-1.5 h-9 px-3 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
                autoLive
                  ? 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-500/15 dark:text-emerald-300 dark:border-emerald-500/30'
                  : 'bg-[var(--bg-card)] text-[var(--text-secondary)] border-[var(--border-default)]'
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${autoLive ? 'bg-[#16A34A] animate-pulse' : 'bg-slate-400'}`}
              />
              {autoLive ? 'Live (15s)' : 'Paused'}
            </button>
            <Button
              variant="secondary"
              loading={refreshing}
              leftIcon={<RefreshCw size={14} />}
              onClick={() => void fetchDashboard(true)}
            >
              Refresh Data
            </Button>
          </div>
        }
      />

      {error && <ErrorState message={error} onRetry={() => void fetchDashboard(true)} />}

      {loading ? (
        <DashboardSkeleton />
      ) : summary ? (
        <>
          {/* 6 KPI Overview Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4">
            <StatCard
              label="Total Consent Records"
              value={totalConsentRecords}
              description={
                summary.consent.total_users != null
                  ? `Across ${summary.consent.total_users} users in SQLite`
                  : 'Across configured consent purposes'
              }
              icon={<Layers size={18} />}
              accent="navy"
              to="/consent"
            />

            <StatCard
              label="Granted Consents"
              value={summary.consent.granted_records}
              description={
                totalConsentRecords > 0
                  ? `${Math.round((summary.consent.granted_records / totalConsentRecords) * 100)}% of tracked records`
                  : 'No active grants recorded'
              }
              icon={<ShieldCheck size={18} />}
              accent="success"
              to="/consent"
              status={<Badge tone="success" size="xs" dot>Active</Badge>}
            />

            <StatCard
              label="Withdrawn Consents"
              value={summary.consent.withdrawn_records}
              description="Suppressed from dependent processing"
              icon={<ShieldX size={18} />}
              accent="danger"
              to="/consent"
            />

            <StatCard
              label="Erasure Requests"
              value={summary.erasure.total}
              description={`${summary.erasure.completed} processed · ${summary.erasure.pending} pending`}
              icon={<Database size={18} />}
              accent="teal"
              to="/erasure"
              status={
                summary.erasure.pending > 0 ? (
                  <Badge tone="warning" size="xs">{summary.erasure.pending} Open</Badge>
                ) : undefined
              }
            />

            {summary.breach ? (
              <StatCard
                label="Security Incidents"
                value={summary.breach.total_incidents}
                description={`${summary.breach.total_events} events · ${summary.breach.export_manifests} exact manifests`}
                icon={<AlertTriangle size={18} />}
                accent={summary.breach.high_risk > 0 ? 'warning' : 'cyan'}
                to="/breach"
                status={
                  summary.breach.high_risk > 0 ? (
                    <Badge tone="danger" size="xs" dot>{summary.breach.high_risk} High</Badge>
                  ) : (
                    <Badge tone="success" size="xs">0 High</Badge>
                  )
                }
              />
            ) : (
              <StatCard
                label="My Subject Scope"
                value={summary.subject_id || user?.username || '—'}
                description="ABAC-scoped personal governance view"
                icon={<Layers size={18} />}
                accent="teal"
                to="/lineage"
              />
            )}

            <StatCard
              label="Audit Verification Status"
              value={summary.audit.valid ? 'Verified' : 'Tampered'}
              description={`${summary.audit.algorithm} · ${summary.audit.verified_events}/${summary.audit.total_events} verified`}
              icon={summary.audit.valid ? <ClipboardCheck size={18} /> : <ShieldAlert size={18} />}
              accent={summary.audit.valid ? 'success' : 'danger'}
              to="/audit-logs"
              status={
                summary.audit.valid ? (
                  <CheckCircle2 size={18} className="text-[#16A34A]" />
                ) : (
                  <XCircle size={18} className="text-[#EF4444]" />
                )
              }
            />
          </div>

          {/* Quick Actions */}
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3.5">
            {quickActions.map((qa) => {
              const Icon = qa.icon;
              return (
                <Link
                  key={qa.to}
                  to={qa.to}
                  className="cg-card cg-card-hover rounded-xl p-4 flex items-start gap-3 group"
                >
                  <div className={`p-2 rounded-xl shrink-0 ${qa.accent}`}>
                    <Icon size={17} />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-xs font-semibold text-[var(--text-primary)] truncate">{qa.title}</p>
                      <ArrowRight
                        size={13}
                        className="text-[var(--text-muted)] group-hover:text-[#06B6D4] group-hover:translate-x-0.5 transition-all shrink-0"
                      />
                    </div>
                    <p className="text-[11px] text-[var(--text-secondary)] mt-0.5 leading-snug">{qa.desc}</p>
                  </div>
                </Link>
              );
            })}
          </div>

          {/* Primary Charts Row */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
            {/* Consent State by Purpose */}
            <div className="cg-card rounded-2xl p-5 lg:col-span-2">
              <div className="flex items-start justify-between gap-2 mb-4">
                <div>
                  <h2 className="text-sm font-bold text-[var(--text-primary)]">Consent State by Purpose</h2>
                  <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                    Live distribution from backend consent records
                  </p>
                </div>
                <Link to="/consent" className="text-xs font-semibold text-[#0891B2] dark:text-[#22D3EE] hover:underline whitespace-nowrap">
                  Manage &rarr;
                </Link>
              </div>
              {consentByPurpose.length > 0 ? (
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={consentByPurpose} barGap={6}>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" vertical={false} />
                      <XAxis dataKey="purpose" tick={{ fontSize: 11, fill: 'var(--chart-text)' }} axisLine={false} tickLine={false} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: 'var(--chart-text)' }} axisLine={false} tickLine={false} />
                      <Tooltip
                        contentStyle={chartTooltipStyle}
                        labelStyle={chartTooltipLabelStyle}
                        itemStyle={chartTooltipItemStyle}
                        cursor={{ fill: 'rgba(6, 182, 212, 0.06)' }}
                      />
                      <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '8px' }} />
                      <Bar dataKey="Granted" fill={CHART_COLORS.cyan} radius={[6, 6, 0, 0]} maxBarSize={40} />
                      <Bar dataKey="Withdrawn" fill={CHART_COLORS.danger} radius={[6, 6, 0, 0]} maxBarSize={40} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <EmptyState compact title="No consent data yet" description="Consent records will appear here once recorded." />
              )}
            </div>

            {/* Consent Status Donut */}
            <div className="cg-card rounded-2xl p-5 flex flex-col">
              <div className="mb-3">
                <h2 className="text-sm font-bold text-[var(--text-primary)]">Consent Distribution</h2>
                <p className="text-xs text-[var(--text-secondary)] mt-0.5">Granted vs withdrawn ratio</p>
              </div>
              {consentStatusPie.length > 0 ? (
                <div className="flex-1 flex flex-col items-center justify-center">
                  <div className="h-48 w-full relative">
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie
                          data={consentStatusPie}
                          cx="50%"
                          cy="50%"
                          innerRadius={56}
                          outerRadius={80}
                          paddingAngle={3}
                          dataKey="value"
                          stroke="none"
                        >
                          {consentStatusPie.map((entry) => (
                            <Cell key={entry.name} fill={entry.color} />
                          ))}
                        </Pie>
                        <Tooltip contentStyle={chartTooltipStyle} itemStyle={chartTooltipItemStyle} />
                      </PieChart>
                    </ResponsiveContainer>
                    <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                      <span className="text-2xl font-bold text-[var(--text-primary)] tabular-nums">
                        {totalConsentRecords}
                      </span>
                      <span className="text-[10px] font-medium uppercase tracking-wider text-[var(--text-muted)]">
                        Records
                      </span>
                    </div>
                  </div>
                  <div className="flex items-center justify-center gap-5 mt-2">
                    {consentStatusPie.map((d) => (
                      <div key={d.name} className="flex items-center gap-1.5 text-xs">
                        <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: d.color }} />
                        <span className="text-[var(--text-secondary)]">{d.name}:</span>
                        <span className="font-semibold text-[var(--text-primary)] tabular-nums">{d.value}</span>
                      </div>
                    ))}
                  </div>
                </div>
              ) : (
                <EmptyState compact title="No records" description="No consent records available yet." />
              )}
            </div>
          </div>

          {/* Secondary Charts Row */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            {/* Erasure Request Status */}
            <div className="cg-card rounded-2xl p-5">
              <div className="flex items-start justify-between gap-2 mb-4">
                <div>
                  <h2 className="text-sm font-bold text-[var(--text-primary)]">Erasure Request Status</h2>
                  <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                    {summary.erasure.total} total tracked requests
                  </p>
                </div>
                <Link to="/erasure" className="text-xs font-semibold text-[#0891B2] dark:text-[#22D3EE] hover:underline">
                  Review &rarr;
                </Link>
              </div>
              {erasureDistribution.length > 0 ? (
                <div className="h-56">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={erasureDistribution} layout="vertical" margin={{ left: 10, right: 16 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" horizontal={false} />
                      <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11, fill: 'var(--chart-text)' }} axisLine={false} tickLine={false} />
                      <YAxis dataKey="name" type="category" width={110} tick={{ fontSize: 11, fill: 'var(--chart-text)' }} axisLine={false} tickLine={false} />
                      <Tooltip contentStyle={chartTooltipStyle} itemStyle={chartTooltipItemStyle} cursor={{ fill: 'rgba(20, 184, 166, 0.06)' }} />
                      <Bar dataKey="value" name="Requests" radius={[0, 6, 6, 0]} maxBarSize={32}>
                        {erasureDistribution.map((entry) => (
                          <Cell key={entry.name} fill={entry.color} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <EmptyState
                  compact
                  title="No erasure requests yet"
                  description="Submit a safe erasure preview to track data discovery and retention decisions."
                  action={
                    <Link to="/erasure">
                      <Button size="sm" variant="cyan">Open Data Erasure</Button>
                    </Link>
                  }
                />
              )}
            </div>

            {/* Incident Severity Distribution OR PII Distribution */}
            {isStaff && (
              <div className="cg-card rounded-2xl p-5">
                <div className="flex items-start justify-between gap-2 mb-4">
                  <div>
                    <h2 className="text-sm font-bold text-[var(--text-primary)]">
                      {incidents.length > 0 ? 'Breach Incident Severity' : 'Discovered PII Distribution'}
                    </h2>
                    <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                      {incidents.length > 0
                        ? `${incidents.length} detected incident(s) grouped by risk level`
                        : summary.inventory
                        ? `${summary.inventory.total_sources} sources · ${summary.inventory.total_records_scanned.toLocaleString()} records scanned`
                        : 'No incidents reported'}
                    </p>
                  </div>
                  <Link
                    to={incidents.length > 0 ? '/breach' : '/lineage'}
                    className="text-xs font-semibold text-[#0891B2] dark:text-[#22D3EE] hover:underline"
                  >
                    Inspect &rarr;
                  </Link>
                </div>

                {incidents.length > 0 ? (
                  <div className="h-56">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={incidentSeverityData}>
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" vertical={false} />
                        <XAxis dataKey="level" tick={{ fontSize: 11, fill: 'var(--chart-text)' }} axisLine={false} tickLine={false} />
                        <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: 'var(--chart-text)' }} axisLine={false} tickLine={false} />
                        <Tooltip contentStyle={chartTooltipStyle} itemStyle={chartTooltipItemStyle} cursor={{ fill: 'rgba(239, 68, 68, 0.05)' }} />
                        <Bar dataKey="count" name="Incidents" radius={[6, 6, 0, 0]} maxBarSize={56}>
                          {incidentSeverityData.map((entry) => (
                            <Cell key={entry.level} fill={entry.fill} />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                ) : piiChartData.length > 0 ? (
                  <div className="h-56">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={piiChartData} layout="vertical" margin={{ left: 10, right: 16 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" horizontal={false} />
                        <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11, fill: 'var(--chart-text)' }} axisLine={false} tickLine={false} />
                        <YAxis dataKey="pii_type" type="category" width={120} tick={{ fontSize: 10, fill: 'var(--chart-text)' }} axisLine={false} tickLine={false} />
                        <Tooltip contentStyle={chartTooltipStyle} itemStyle={chartTooltipItemStyle} />
                        <Bar dataKey="source_count" name="Sources" fill={CHART_COLORS.teal} radius={[0, 6, 6, 0]} maxBarSize={24} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                ) : (
                  <EmptyState compact title="No incidents or PII inventory data" description="Security and discovery telemetry will appear here." />
                )}
              </div>
            )}

            {!isStaff && (
              <div className="cg-card rounded-2xl p-6 flex flex-col justify-center gap-3">
                <div className="h-10 w-10 rounded-xl bg-cyan-50 dark:bg-cyan-500/15 text-[#0891B2] dark:text-cyan-300 flex items-center justify-center">
                  <ShieldCheck size={20} />
                </div>
                <h2 className="text-base font-bold text-[var(--text-primary)]">Your Privacy Rights</h2>
                <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                  Review and control purpose-specific consent, inspect every configured store containing your personal
                  data, submit safe erasure requests with transparent retention rules, and verify the integrity of your
                  audit history.
                </p>
                <div className="pt-1">
                  <Link to="/consent">
                    <Button size="sm" variant="cyan">Manage My Consents</Button>
                  </Link>
                </div>
              </div>
            )}
          </div>

          {/* Pending Erasure Requests & Recent Security Incidents Watch Strip */}
          <div className={`grid grid-cols-1 ${isStaff ? 'lg:grid-cols-2' : ''} gap-5`}>
            <div className="cg-card rounded-2xl overflow-hidden flex flex-col">
              <div className="px-5 py-4 border-b border-[var(--border-subtle)] flex items-center justify-between gap-3">
                <div className="flex items-center gap-2.5">
                  <div className="p-1.5 rounded-lg bg-teal-50 dark:bg-teal-500/15 text-[#0F766E] dark:text-teal-300">
                    <Database size={16} />
                  </div>
                  <div>
                    <h2 className="text-sm font-bold text-[var(--text-primary)]">Pending Erasure Requests</h2>
                    <p className="text-[11px] text-[var(--text-secondary)]">Awaiting review or policy execution</p>
                  </div>
                </div>
                <Link to="/erasure" className="text-xs font-semibold text-[#0891B2] dark:text-[#22D3EE] hover:underline whitespace-nowrap">
                  Manage &rarr;
                </Link>
              </div>
              {(() => {
                const pending = erasureRequests.filter((r) => ['REQUESTED', 'PREVIEWED', 'REVIEW_REQUIRED'].includes(r.status)).slice(0, 3);
                if (pending.length === 0) {
                  return <EmptyState compact title="No pending erasure requests" description="New preview requests will appear here." />;
                }
                return (
                  <div className="divide-y divide-[var(--border-subtle)]">
                    {pending.map((r) => (
                      <Link
                        key={r.request_id}
                        to="/erasure"
                        className="px-5 py-3 flex items-center justify-between gap-3 hover:bg-[var(--bg-subtle)]/60 transition-colors"
                      >
                        <div className="min-w-0">
                          <p className="font-mono text-xs font-semibold text-[var(--text-primary)] truncate">
                            {r.user_id} <span className="text-[var(--text-muted)] font-normal">&middot; {r.request_id.slice(0, 8)}…</span>
                          </p>
                          <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">
                            {r.preview?.locations?.length || 0} location(s) &middot; {r.requested_at.slice(0, 10)}
                          </p>
                        </div>
                        <Badge tone={r.status === 'REVIEW_REQUIRED' ? 'danger' : 'warning'} size="xs" dot>
                          {r.status}
                        </Badge>
                      </Link>
                    ))}
                  </div>
                );
              })()}
            </div>

            {isStaff && (
              <div className="cg-card rounded-2xl overflow-hidden flex flex-col">
                <div className="px-5 py-4 border-b border-[var(--border-subtle)] flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2.5">
                    <div className="p-1.5 rounded-lg bg-amber-50 dark:bg-amber-500/15 text-[#D97706] dark:text-amber-300">
                      <AlertTriangle size={16} />
                    </div>
                    <div>
                      <h2 className="text-sm font-bold text-[var(--text-primary)]">Recent Security Incidents</h2>
                      <p className="text-[11px] text-[var(--text-secondary)]">Latest 3 detected alerts</p>
                    </div>
                  </div>
                  <Link to="/breach" className="text-xs font-semibold text-[#0891B2] dark:text-[#22D3EE] hover:underline whitespace-nowrap">
                    Investigate &rarr;
                  </Link>
                </div>
                {incidents.length === 0 ? (
                  <EmptyState compact title="No active security incidents" description="Detected incidents will appear here automatically." />
                ) : (
                  <div className="divide-y divide-[var(--border-subtle)]">
                    {incidents.slice(0, 3).map((inc) => (
                      <Link
                        key={inc.incident_id}
                        to="/breach"
                        className="px-5 py-3 flex items-center justify-between gap-3 hover:bg-[var(--bg-subtle)]/60 transition-colors"
                      >
                        <div className="min-w-0">
                          <p className="text-xs font-semibold text-[var(--text-primary)] truncate">
                            {inc.activity || inc.incident_id}
                          </p>
                          <p className="font-mono text-[11px] text-[var(--text-secondary)] mt-0.5 truncate">
                            {inc.incident_id} {inc.actor_id ? `· ${inc.actor_id}` : ''}
                          </p>
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <Badge
                            size="xs"
                            tone={inc.risk_level.toUpperCase() === 'HIGH' ? 'danger' : inc.risk_level.toUpperCase() === 'MEDIUM' ? 'warning' : 'info'}
                            dot
                          >
                            {inc.risk_level}{inc.risk_score != null ? ` · ${inc.risk_score}` : ''}
                          </Badge>
                        </div>
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Recent Activity Timeline */}
          <div className="cg-card rounded-2xl overflow-hidden">
            <div className="px-5 py-4 border-b border-[var(--border-subtle)] flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <div className="p-1.5 rounded-lg bg-cyan-50 dark:bg-cyan-500/15 text-[#0891B2] dark:text-cyan-300">
                  <Activity size={16} />
                </div>
                <div>
                  <h2 className="text-sm font-bold text-[var(--text-primary)]">Recent Governance Activity</h2>
                  <p className="text-[11px] text-[var(--text-secondary)]">Latest 4 recorded events from the audit log</p>
                </div>
              </div>
              <Link to="/audit-logs" className="text-xs font-semibold text-[#0891B2] dark:text-[#22D3EE] hover:underline whitespace-nowrap">
                Full Audit Log &rarr;
              </Link>
            </div>

            {activity.length === 0 ? (
              <EmptyState
                compact
                title="No governance activity recorded yet"
                description="Events such as consent updates, erasure requests, and incident detections will appear here."
              />
            ) : (
              <div className="divide-y divide-[var(--border-subtle)]">
                {activity.map((ev) => {
                  const { Icon, cls } = activityIcon(ev.event_type);
                  return (
                    <div
                      key={ev.event_id}
                      className="px-5 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3 hover:bg-[var(--bg-subtle)]/50 transition-colors"
                    >
                      <div className="flex items-start gap-3 min-w-0">
                        <div className={`p-2 rounded-xl shrink-0 mt-0.5 ${cls}`}>
                          <Icon size={15} />
                        </div>
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono text-xs font-semibold text-[var(--text-primary)]">
                              {ev.event_type}
                            </span>
                            <Badge tone={formatOutcomeTone(ev.outcome)} size="xs">
                              {ev.outcome}
                            </Badge>
                          </div>
                          <p className="text-xs text-[var(--text-secondary)] mt-0.5 truncate">
                            Actor: <span className="font-medium text-[var(--text-primary)]">{ev.actor_id}</span>
                            {ev.subject_id && (
                              <>
                                {' '}&middot; Subject:{' '}
                                <span className="font-mono text-[#0891B2] dark:text-[#22D3EE]">{ev.subject_id}</span>
                              </>
                            )}
                            {' '}&middot; <span className="font-mono text-[11px]">{ev.resource}</span>
                          </p>
                        </div>
                      </div>
                      <span className="inline-flex items-center gap-1.5 text-[11px] font-mono text-[var(--text-muted)] whitespace-nowrap shrink-0 pl-10 sm:pl-0">
                        <Clock size={11} />
                        {ev.occurred_at.replace('T', ' ').slice(0, 19)} UTC
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </>
      ) : null}
    </div>
  );
}
