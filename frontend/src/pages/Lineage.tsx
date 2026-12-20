import { useCallback, useEffect, useMemo, useState } from 'react';
import { Network, Database, Search, Layers, RotateCcw } from 'lucide-react';
import { api, extractErrorMessage } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { Badge, Button, Drawer, EmptyState, ErrorState, PageHeader, StatCard, type BadgeTone } from '../components/ui';
import { CardSkeleton } from '../components/Skeleton';

interface InventorySource {
  source_id: string;
  layer: string;
  location: string;
  record_count: number;
  pii_types: string[];
  retention_policy: string;
}

interface DataInventory {
  data_root: string;
  total_sources: number;
  total_records_scanned: number;
  sources: InventorySource[];
}

interface LineageNode {
  id: string;
  label: string;
  group: string;
  records: number;
  retention_policy?: string;
}

interface LineageGraph {
  user_id: string;
  locations_found: number;
  total_records_matched: number;
  nodes: LineageNode[];
  edges: Array<{ from: string; to: string; label: string }>;
}

function policyTone(policy?: string): BadgeTone {
  if (policy === 'DELETE') return 'success';
  if (policy === 'ANONYMIZE' || policy === 'REDACT') return 'info';
  if (policy === 'RETAIN_EXCEPTION') return 'warning';
  return 'neutral';
}

export default function Lineage() {
  const { user } = useAuth();
  const { toast } = useToast();
  const isStaff = user?.role !== 'customer';

  const [userId, setUserId] = useState(user?.subject_id || '');
  const [graph, setGraph] = useState<LineageGraph | null>(null);
  const [inventory, setInventory] = useState<DataInventory | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [selectedNode, setSelectedNode] = useState<LineageNode | null>(null);
  const [invSearch, setInvSearch] = useState('');
  const [policyFilter, setPolicyFilter] = useState('ALL');

  const loadLineage = useCallback(async (uid: string, manual = false) => {
    setLoading(true);
    setError('');
    try {
      const res = await api.get<LineageGraph>(`/api/lineage/${encodeURIComponent(uid)}`);
      setGraph(res.data);
      if (manual) toast('success', 'Lineage traced', `Found ${res.data.locations_found} source(s) for ${uid}.`);
    } catch (err) {
      const msg = extractErrorMessage(err, 'Failed to load data lineage.');
      setError(msg);
      if (manual) toast('error', 'Trace failed', msg);
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    let active = true;
    const fetchForUser = (uid: string) => {
      setUserId(uid);
      api
        .get<LineageGraph>(`/api/lineage/${encodeURIComponent(uid)}`)
        .then((res) => active && setGraph(res.data))
        .catch((err) => active && setError(extractErrorMessage(err, 'Failed to load data lineage.')))
        .finally(() => active && setLoading(false));
    };

    if (user?.subject_id) {
      fetchForUser(user.subject_id);
    } else {
      api
        .get<{ users: Array<{ id: string }> }>('/api/consents/users?limit=1')
        .then((res) => {
          if (!active) return;
          const first = res.data.users?.[0]?.id;
          if (first) fetchForUser(first);
          else setLoading(false);
        })
        .catch(() => active && setLoading(false));
    }

    if (isStaff) {
      api
        .get<DataInventory>('/api/data-inventory')
        .then((res) => active && setInventory(res.data))
        .catch(() => active && setInventory(null));
    }
    return () => {
      active = false;
    };
  }, [isStaff, user?.subject_id]);

  const filteredSources = useMemo(() => {
    const q = invSearch.trim().toLowerCase();
    return (inventory?.sources || []).filter((s) => {
      if (policyFilter !== 'ALL' && s.retention_policy !== policyFilter) return false;
      if (q && !s.location.toLowerCase().includes(q) && !s.layer.toLowerCase().includes(q) && !s.pii_types.some((t) => t.toLowerCase().includes(q))) {
        return false;
      }
      return true;
    });
  }, [inventory, invSearch, policyFilter]);

  const uniquePolicies = useMemo(() => {
    return Array.from(new Set((inventory?.sources || []).map((s) => s.retention_policy))).sort();
  }, [inventory]);

  const nodeColors = (policy?: string) => {
    if (policy === 'DELETE') return { fill: '#ECFDF5', stroke: '#16A34A', text: '#15803D' };
    if (policy === 'ANONYMIZE' || policy === 'REDACT') return { fill: '#ECFEFF', stroke: '#06B6D4', text: '#0E7490' };
    if (policy === 'RETAIN_EXCEPTION') return { fill: '#FFFBEB', stroke: '#F59E0B', text: '#B45309' };
    return { fill: '#F1F5F9', stroke: '#94A3B8', text: '#334155' };
  };

  const renderGraphSvg = () => {
    if (!graph || graph.nodes.length === 0) {
      return <EmptyState compact title="No lineage nodes found" description="No personal data copies matched this subject." />;
    }
    const subjectNodes = graph.nodes.filter((n) => n.group === 'subject');
    const hubNodes = graph.nodes.filter((n) => n.id.startsWith('hub:'));
    const leafNodes = graph.nodes.filter((n) => n.group !== 'subject' && !n.id.startsWith('hub:'));

    const width = 940;
    const height = Math.max(360, leafNodes.length * 52 + 80);
    const positions = new Map<string, { x: number; y: number }>();

    subjectNodes.forEach((n) => positions.set(n.id, { x: 105, y: height / 2 }));
    hubNodes.forEach((n, i) => positions.set(n.id, { x: 375, y: ((i + 1) / (hubNodes.length + 1)) * height }));
    leafNodes.forEach((n, i) => {
      positions.set(n.id, { x: 700, y: 44 + i * ((height - 88) / Math.max(1, leafNodes.length - 1 || 1)) });
    });

    return (
      <div className="overflow-x-auto rounded-xl border border-[var(--border-default)] bg-[var(--bg-subtle)]/70 p-3">
        <svg width={width} height={height} className="min-w-[820px] mx-auto" role="img" aria-label={`Data lineage graph for ${graph.user_id}`}>
          {graph.edges.map((edge, idx) => {
            const p1 = positions.get(edge.from);
            const p2 = positions.get(edge.to);
            if (!p1 || !p2) return null;
            const mx = (p1.x + p2.x) / 2;
            return (
              <path
                key={idx}
                d={`M ${p1.x + 70} ${p1.y} C ${mx} ${p1.y}, ${mx} ${p2.y}, ${p2.x - 95} ${p2.y}`}
                fill="none"
                stroke="#06B6D4"
                strokeOpacity={0.48}
                strokeWidth={1.7}
              />
            );
          })}

          {subjectNodes.map((n) => {
            const p = positions.get(n.id)!;
            return (
              <g key={n.id} transform={`translate(${p.x}, ${p.y})`} className="cursor-pointer" onClick={() => setSelectedNode(n)}>
                <rect x={-72} y={-28} width={144} height={56} rx={14} fill="#0B1220" stroke="#06B6D4" strokeWidth={2.2} />
                <text textAnchor="middle" y={-5} fill="#67E8F9" fontSize={9.5} fontWeight={700}>DATA SUBJECT</text>
                <text textAnchor="middle" y={14} fill="#FFFFFF" fontSize={13} fontFamily="JetBrains Mono, monospace" fontWeight={700}>{n.label}</text>
              </g>
            );
          })}

          {hubNodes.map((n) => {
            const p = positions.get(n.id)!;
            return (
              <g key={n.id} transform={`translate(${p.x}, ${p.y})`} className="cursor-pointer" onClick={() => setSelectedNode(n)}>
                <rect x={-80} y={-23} width={160} height={46} rx={12} fill="#111C32" stroke="#14B8A6" strokeWidth={1.8} />
                <text textAnchor="middle" y={5} fill="#F1F5F9" fontSize={12} fontWeight={600}>{n.label}</text>
              </g>
            );
          })}

          {leafNodes.map((n) => {
            const p = positions.get(n.id)!;
            const c = nodeColors(n.retention_policy);
            return (
              <g
                key={n.id}
                transform={`translate(${p.x}, ${p.y})`}
                className="cursor-pointer transition-opacity hover:opacity-85"
                onClick={() => setSelectedNode(n)}
              >
                <rect x={-95} y={-19} width={285} height={38} rx={9} fill={c.fill} stroke={c.stroke} strokeWidth={1.5} />
                <text x={-82} y={-2} fill={c.text} fontSize={11} fontFamily="JetBrains Mono, monospace" fontWeight={700}>
                  {n.label.length > 27 ? `${n.label.slice(0, 27)}…` : n.label}
                </text>
                <text x={-82} y={12} fill="#475569" fontSize={9.5}>
                  {n.records} rec &middot; {n.retention_policy || 'REVIEW'}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
    );
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="PII Inventory & Data Lineage"
        description="Discover personal data stores and interactively trace where a subject's records reside."
        actions={
          isStaff ? (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (userId.trim()) void loadLineage(userId.trim(), true);
              }}
              className="flex items-center gap-2"
            >
              <input
                value={userId}
                onChange={(e) => setUserId(e.target.value)}
                aria-label="Subject ID to trace"
                className="cg-input rounded-lg px-3 py-2 text-xs font-mono w-36"
              />
              <Button type="submit" variant="cyan" leftIcon={<Search size={14} />} loading={loading}>
                Trace Subject
              </Button>
            </form>
          ) : undefined
        }
      />

      {error && <ErrorState message={error} onRetry={() => void loadLineage(userId, true)} />}

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard label="Matched Sources" value={graph?.locations_found ?? 0} description={`For ${graph?.user_id || userId}`} icon={<Network size={18} />} accent="cyan" />
        <StatCard label="Matched Records" value={graph?.total_records_matched ?? 0} description="Across SQLite, JSON, and logs" icon={<Database size={18} />} accent="teal" />
        <StatCard
          label="Inventory Sources"
          value={inventory?.total_sources ?? '—'}
          description={inventory ? `${inventory.total_records_scanned.toLocaleString()} total records scanned` : 'Staff-only global scan'}
          icon={<Layers size={18} />}
          accent="navy"
        />
      </div>

      {/* Lineage Graph */}
      <div className="cg-card rounded-2xl p-5 sm:p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-[var(--text-primary)]">
              Interactive Lineage Graph &mdash;{' '}
              <span className="font-mono text-[#0891B2] dark:text-[#22D3EE]">{graph?.user_id || userId}</span>
            </h2>
            <p className="text-xs text-[var(--text-secondary)]">Click any node to inspect record counts and retention policy.</p>
          </div>
          <div className="flex flex-wrap gap-1.5">
            <Badge tone="success" size="xs" dot>DELETE</Badge>
            <Badge tone="info" size="xs" dot>ANONYMIZE / REDACT</Badge>
            <Badge tone="warning" size="xs" dot>RETAIN_EXCEPTION</Badge>
          </div>
        </div>
        {loading ? <CardSkeleton className="h-[340px]" /> : renderGraphSvg()}
      </div>

      {/* Inventory Table (Staff) */}
      {isStaff && inventory && (
        <div className="cg-card rounded-2xl overflow-hidden">
          <div className="px-5 py-4 border-b border-[var(--border-subtle)] flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-bold text-[var(--text-primary)]">
                Discovered PII Data Inventory ({filteredSources.length})
              </h2>
              <p className="text-xs text-[var(--text-secondary)]">
                Root: <code className="font-mono">{inventory.data_root}</code> &middot;{' '}
                {inventory.total_records_scanned.toLocaleString()} records scanned
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative">
                <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--text-muted)]" />
                <input
                  value={invSearch}
                  onChange={(e) => setInvSearch(e.target.value)}
                  placeholder="Filter sources or PII..."
                  className="cg-input rounded-lg pl-8 pr-3 py-1.5 text-xs w-48"
                />
              </div>
              <select
                value={policyFilter}
                onChange={(e) => setPolicyFilter(e.target.value)}
                aria-label="Filter by retention policy"
                className="cg-input rounded-lg px-2.5 py-1.5 text-xs"
              >
                <option value="ALL">All Policies</option>
                {uniquePolicies.map((p) => (
                  <option key={p} value={p}>{p}</option>
                ))}
              </select>
              {(invSearch || policyFilter !== 'ALL') && (
                <Button variant="ghost" size="xs" leftIcon={<RotateCcw size={12} />} onClick={() => { setInvSearch(''); setPolicyFilter('ALL'); }}>
                  Reset
                </Button>
              )}
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[var(--bg-subtle)] text-[var(--text-secondary)] uppercase tracking-wider text-[11px] border-b border-[var(--border-default)]">
                <tr>
                  <th className="px-4 py-3 font-semibold">Source Location</th>
                  <th className="px-4 py-3 font-semibold">Layer</th>
                  <th className="px-4 py-3 font-semibold">Records</th>
                  <th className="px-4 py-3 font-semibold">Detected PII Types</th>
                  <th className="px-4 py-3 font-semibold">Retention Policy</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {filteredSources.map((src) => (
                  <tr key={src.source_id} className="hover:bg-[var(--bg-subtle)]/60 transition-colors">
                    <td className="px-4 py-3 font-mono font-semibold text-[var(--text-primary)]">
                      <span className="inline-flex items-center gap-2">
                        <Database size={13} className="text-[#06B6D4] shrink-0" />
                        {src.location}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-[var(--text-secondary)]">{src.layer}</td>
                    <td className="px-4 py-3 font-semibold text-[var(--text-primary)] tabular-nums">
                      {src.record_count.toLocaleString()}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {src.pii_types.map((t) => (
                          <Badge key={t} tone="teal" size="xs" mono>{t}</Badge>
                        ))}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <Badge tone={policyTone(src.retention_policy)} size="xs" mono>
                        {src.retention_policy}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Node Inspector Drawer */}
      <Drawer
        open={Boolean(selectedNode)}
        onClose={() => setSelectedNode(null)}
        size="md"
        title={selectedNode?.label || 'Node Details'}
        subtitle={selectedNode ? `Group: ${selectedNode.group}` : undefined}
        badge={
          selectedNode?.retention_policy ? (
            <Badge tone={policyTone(selectedNode.retention_policy)} mono>
              {selectedNode.retention_policy}
            </Badge>
          ) : null
        }
      >
        {selectedNode && (
          <div className="space-y-3 text-xs">
            <div className="p-3.5 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-default)]">
              <p className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] font-semibold">Node ID</p>
              <p className="font-mono text-[var(--text-primary)] mt-1 break-all">{selectedNode.id}</p>
            </div>
            <div className="p-3.5 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-default)]">
              <p className="text-[10px] uppercase tracking-wider text-[var(--text-muted)] font-semibold">Matched Records</p>
              <p className="text-2xl font-bold text-[var(--text-primary)] mt-1 tabular-nums">{selectedNode.records}</p>
            </div>
            <p className="text-[var(--text-secondary)] leading-relaxed">
              This node was discovered dynamically from the configured backend data stores for subject{' '}
              <span className="font-mono text-[var(--text-primary)]">{graph?.user_id}</span>.
            </p>
          </div>
        )}
      </Drawer>
    </div>
  );
}
