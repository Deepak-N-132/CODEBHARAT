import { useEffect, useMemo, useState } from 'react';
import {
  LockKeyhole,
  ShieldCheck,
  ArrowRight,
  AlertCircle,
  CheckCircle2,
  Check,
  Network,
  Fingerprint,
  Activity,
  Eye,
  EyeOff,
  UserPlus,
  LogIn,
} from 'lucide-react';
import { api, extractErrorMessage } from '../lib/api';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { Button } from './ui';

interface DatasetUser {
  id: string;
  name?: string;
  email?: string;
}

type AuthMode = 'login' | 'register';

const EMAIL_REGEX = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;

function checkPasswordRules(pw: string) {
  return [
    { key: 'len', label: 'At least 8 characters', passed: pw.length >= 8 },
    { key: 'upper', label: 'One uppercase letter (A–Z)', passed: /[A-Z]/.test(pw) },
    { key: 'lower', label: 'One lowercase letter (a–z)', passed: /[a-z]/.test(pw) },
    { key: 'digit', label: 'One number (0–9)', passed: /[0-9]/.test(pw) },
    { key: 'special', label: 'One special character (!@#$…)', passed: /[^A-Za-z0-9\s]/.test(pw) },
  ];
}

export default function LoginView() {
  const { login, register } = useAuth();
  const { toast } = useToast();

  const [mode, setMode] = useState<AuthMode>('login');
  const [registeredCount, setRegisteredCount] = useState<number | null>(null);
  const [datasetUsers, setDatasetUsers] = useState<DatasetUser[]>([]);

  // Sign In state
  const [loginEmail, setLoginEmail] = useState('');
  const [loginPassword, setLoginPassword] = useState('');
  const [showLoginPassword, setShowLoginPassword] = useState(false);

  // Create Account state
  const [regFullName, setRegFullName] = useState('');
  const [regEmail, setRegEmail] = useState('');
  const [regRole, setRegRole] = useState<'admin' | 'responder' | 'operator' | 'customer'>('admin');
  const [regSubjectId, setRegSubjectId] = useState('');
  const [regPassword, setRegPassword] = useState('');
  const [regConfirmPassword, setRegConfirmPassword] = useState('');
  const [showRegPassword, setShowRegPassword] = useState(false);

  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const passwordRules = useMemo(() => checkPasswordRules(regPassword), [regPassword]);
  const passwordPassedCount = passwordRules.filter((r) => r.passed).length;
  const allPasswordRulesPassed = passwordPassedCount === passwordRules.length;
  const emailValid = EMAIL_REGEX.test(regEmail.trim());

  useEffect(() => {
    let active = true;
    api
      .get<{ registered_accounts: number }>('/api/auth/status')
      .then((res) => {
        if (!active) return;
        setRegisteredCount(res.data.registered_accounts);
        if (res.data.registered_accounts === 0) {
          setMode('register');
        }
      })
      .catch(() => {
        if (active) setRegisteredCount(null);
      });

    api
      .get<{ users: DatasetUser[] }>('/api/consents/users?limit=100')
      .then((res) => {
        if (!active) return;
        const users = res.data.users || [];
        setDatasetUsers(users);
        if (users.length > 0) {
          setRegSubjectId(users[0].id);
        }
      })
      .catch(() => {
        if (active) setDatasetUsers([]);
      });

    return () => {
      active = false;
    };
  }, []);

  const switchMode = (next: AuthMode) => {
    setMode(next);
    setError('');
    if (next === 'register') setSuccess('');
  };

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSuccess('');
    const cleanEmail = loginEmail.trim().toLowerCase();
    if (!EMAIL_REGEX.test(cleanEmail)) {
      setError('Enter a valid email address (e.g. name@example.com).');
      return;
    }
    if (!loginPassword) {
      setError('Enter your password.');
      return;
    }
    setSubmitting(true);
    try {
      await login(cleanEmail, loginPassword);
    } catch (err) {
      setError(extractErrorMessage(err, 'Invalid email address or password.'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setSuccess('');

    const cleanName = regFullName.trim();
    const cleanEmail = regEmail.trim().toLowerCase();

    if (cleanName.length < 2) {
      setError('Full name must be at least 2 characters.');
      return;
    }
    if (!EMAIL_REGEX.test(cleanEmail) || cleanEmail.length > 120) {
      setError('Enter a valid email address (e.g. name@example.com).');
      return;
    }
    const failedRule = passwordRules.find((r) => !r.passed);
    if (failedRule) {
      setError(`Password requirement missing: ${failedRule.label}.`);
      return;
    }
    if (regPassword !== regConfirmPassword) {
      setError('Passwords do not match.');
      return;
    }
    if (regRole === 'customer' && !regSubjectId.trim()) {
      setError('Select a subject ID from the dataset for a customer account.');
      return;
    }

    setSubmitting(true);
    try {
      const created = await register({
        username: cleanEmail,
        password: regPassword,
        display_name: cleanName,
        role: regRole,
        subject_id: regRole === 'customer' ? regSubjectId.trim() : null,
      });
      setRegisteredCount((c) => (c ?? 0) + 1);
      setLoginEmail(created.username);
      setLoginPassword('');
      setRegFullName('');
      setRegEmail('');
      setRegPassword('');
      setRegConfirmPassword('');
      setMode('login');
      setSuccess(`Account created for ${created.username}. Sign in with your password to continue.`);
      toast('success', 'Account created', `You can now sign in with ${created.username}.`);
    } catch (err) {
      setError(extractErrorMessage(err, 'Could not create account.'));
    } finally {
      setSubmitting(false);
    }
  };

  const strengthBarColor =
    passwordPassedCount <= 2
      ? 'bg-[#EF4444]'
      : passwordPassedCount <= 4
      ? 'bg-[#F59E0B]'
      : 'bg-[#16A34A]';

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] flex items-center justify-center p-4 sm:p-6">
      <div className="animate-modal w-full max-w-5xl grid md:grid-cols-12 rounded-3xl overflow-hidden bg-[var(--bg-card)] border border-[var(--border-default)] shadow-2xl">
        {/* Left Navy Security Showcase */}
        <div className="md:col-span-7 bg-[#0B1220] text-white p-8 sm:p-10 lg:p-12 flex flex-col justify-between relative overflow-hidden">
          <div className="cg-dot-pattern absolute inset-0 opacity-25 pointer-events-none" />
          <div className="relative z-10 space-y-8">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#111C32] border border-white/10 text-cyan-300 text-[11px] font-semibold tracking-wide">
              <span className="h-1.5 w-1.5 rounded-full bg-[#06B6D4]" />
              Privacy &amp; Security Governance
            </div>

            <div className="flex items-center gap-3.5">
              <div className="h-12 w-12 rounded-2xl bg-gradient-to-br from-[#06B6D4] to-[#14B8A6] flex items-center justify-center text-[#0B1220] shadow-lg shadow-cyan-500/20">
                <LockKeyhole size={26} strokeWidth={2.4} />
              </div>
              <div>
                <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight text-white">RevokeMap</h1>
                <p className="text-xs text-cyan-300/85 font-medium tracking-wide">
                  The Consent Paradox &mdash; When Every Click Says Yes
                </p>
              </div>
            </div>

            <div className="space-y-3">
              <h2 className="text-2xl sm:text-[28px] font-bold leading-snug text-white">
                The failure isn&apos;t the button. It&apos;s the missing map and follow-through.
              </h2>
              <p className="text-sm text-slate-300/90 leading-relaxed max-w-lg">
                Turn consent withdrawal into a traceable security workflow: map data destinations, enforce policy
                blocks, detect suspicious access, and issue verifiable status receipts.
              </p>
            </div>

            <div className="grid sm:grid-cols-2 gap-3 pt-1">
              {[
                { icon: ShieldCheck, title: 'Purpose & Policy Control', desc: 'Enforce real-time consent & blocks' },
                { icon: Network, title: 'Traceable Revocation', desc: 'Map stores, exceptions & evidence' },
                { icon: Activity, title: 'Breach Intelligence', desc: 'Anomaly detection & risk scoring' },
                { icon: Fingerprint, title: 'Tamper-Evident Audit', desc: 'HMAC-SHA256 hash-chain integrity' },
              ].map((feat) => {
                const Icon = feat.icon;
                return (
                  <div
                    key={feat.title}
                    className="p-3.5 rounded-xl bg-[#111C32]/90 border border-white/[0.08] flex items-start gap-3"
                  >
                    <div className="p-2 rounded-lg bg-[#06B6D4]/15 text-[#06B6D4] shrink-0">
                      <Icon size={16} />
                    </div>
                    <div>
                      <p className="text-xs font-semibold text-white">{feat.title}</p>
                      <p className="text-[11px] text-slate-400 mt-0.5 leading-snug">{feat.desc}</p>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <p className="relative z-10 text-[11px] text-slate-400 mt-8 pt-5 border-t border-white/[0.08]">
            Connected directly to your local dataset (<code className="text-slate-200 font-mono">test_seed_app</code>) &middot; Role-based access strictly enforced.
          </p>
        </div>

        {/* Right Sign-In / Create Account Panel */}
        <div className="md:col-span-5 p-8 sm:p-10 flex flex-col justify-center bg-[var(--bg-card)]">
          {/* Mode Switcher */}
          <div className="grid grid-cols-2 gap-1 p-1 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border-default)] mb-6">
            <button
              type="button"
              onClick={() => switchMode('login')}
              className={`flex items-center justify-center gap-1.5 py-2 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                mode === 'login'
                  ? 'bg-[var(--bg-card)] text-[var(--text-primary)] shadow-xs'
                  : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              <LogIn size={14} /> Sign In
            </button>
            <button
              type="button"
              onClick={() => switchMode('register')}
              className={`flex items-center justify-center gap-1.5 py-2 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                mode === 'register'
                  ? 'bg-[var(--bg-card)] text-[var(--text-primary)] shadow-xs'
                  : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              <UserPlus size={14} /> Create Account
            </button>
          </div>

          <div className="mb-5">
            <h3 className="text-xl font-bold text-[var(--text-primary)]">
              {mode === 'login' ? 'Sign in to RevokeMap' : 'Create an account'}
            </h3>
            <p className="text-xs text-[var(--text-secondary)] mt-1">
              {mode === 'login'
                ? 'Sign in using your registered email address and password.'
                : registeredCount === 0
                ? 'No accounts exist yet. Create your first account to get started.'
                : 'Register with your full name, email address, and a strong password.'}
            </p>
          </div>

          {error && (
            <div
              role="alert"
              className="mb-4 flex items-start gap-2.5 bg-red-50 dark:bg-red-500/12 border border-red-200 dark:border-red-500/30 text-red-700 dark:text-red-300 text-xs p-3 rounded-xl"
            >
              <AlertCircle size={16} className="shrink-0 mt-0.5" />
              <span>{error}</span>
            </div>
          )}

          {success && (
            <div
              role="status"
              className="mb-4 flex items-start gap-2.5 bg-emerald-50 dark:bg-emerald-500/12 border border-emerald-200 dark:border-emerald-500/30 text-emerald-700 dark:text-emerald-300 text-xs p-3 rounded-xl"
            >
              <CheckCircle2 size={16} className="shrink-0 mt-0.5" />
              <span>{success}</span>
            </div>
          )}

          {mode === 'login' ? (
            <form onSubmit={handleLogin} className="space-y-4">
              <div>
                <label htmlFor="login-email" className="block text-xs font-semibold text-[var(--text-primary)] mb-1.5">
                  Email Address
                </label>
                <input
                  id="login-email"
                  type="email"
                  autoComplete="email"
                  value={loginEmail}
                  onChange={(e) => setLoginEmail(e.target.value)}
                  placeholder="name@example.com"
                  required
                  className="cg-input w-full rounded-xl px-3.5 py-2.5 text-sm"
                />
              </div>

              <div>
                <label htmlFor="login-password" className="block text-xs font-semibold text-[var(--text-primary)] mb-1.5">
                  Password
                </label>
                <div className="relative">
                  <input
                    id="login-password"
                    type={showLoginPassword ? 'text' : 'password'}
                    autoComplete="current-password"
                    value={loginPassword}
                    onChange={(e) => setLoginPassword(e.target.value)}
                    placeholder="Enter your password"
                    required
                    className="cg-input w-full rounded-xl pl-3.5 pr-10 py-2.5 text-sm"
                  />
                  <button
                    type="button"
                    onClick={() => setShowLoginPassword((v) => !v)}
                    aria-label={showLoginPassword ? 'Hide password' : 'Show password'}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                  >
                    {showLoginPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                  </button>
                </div>
              </div>

              <Button
                type="submit"
                variant="primary"
                size="lg"
                loading={submitting}
                rightIcon={<ArrowRight size={16} />}
                className="w-full"
              >
                {submitting ? 'Authenticating...' : 'Sign In'}
              </Button>

              <p className="text-center text-xs text-[var(--text-secondary)] pt-1">
                Don&apos;t have an account?{' '}
                <button
                  type="button"
                  onClick={() => switchMode('register')}
                  className="font-semibold text-[#0891B2] dark:text-[#22D3EE] hover:underline cursor-pointer"
                >
                  Create one
                </button>
              </p>
            </form>
          ) : (
            <form onSubmit={handleRegister} noValidate className="space-y-3.5">
              <div>
                <label htmlFor="reg-full-name" className="block text-xs font-semibold text-[var(--text-primary)] mb-1">
                  Full Name
                </label>
                <input
                  id="reg-full-name"
                  type="text"
                  autoComplete="name"
                  maxLength={80}
                  value={regFullName}
                  onChange={(e) => setRegFullName(e.target.value)}
                  placeholder="Enter your full name"
                  required
                  className="cg-input w-full rounded-xl px-3.5 py-2 text-sm"
                />
              </div>

              <div>
                <label htmlFor="reg-email" className="block text-xs font-semibold text-[var(--text-primary)] mb-1">
                  Email Address
                </label>
                <input
                  id="reg-email"
                  type="email"
                  autoComplete="email"
                  maxLength={120}
                  value={regEmail}
                  onChange={(e) => setRegEmail(e.target.value)}
                  placeholder="name@example.com"
                  required
                  className="cg-input w-full rounded-xl px-3.5 py-2 text-sm"
                />
                {regEmail.trim().length > 0 && !emailValid && (
                  <p className="text-[11px] text-[#EF4444] mt-1">Enter a valid email address (e.g. name@example.com).</p>
                )}
              </div>

              <div>
                <label htmlFor="reg-role" className="block text-xs font-semibold text-[var(--text-primary)] mb-1">
                  Role
                </label>
                <select
                  id="reg-role"
                  value={regRole}
                  onChange={(e) => setRegRole(e.target.value as typeof regRole)}
                  className="cg-input w-full rounded-xl px-3 py-2 text-sm"
                >
                  <option value="admin">Admin</option>
                  <option value="operator">Operator</option>
                  <option value="responder">Responder</option>
                  <option value="customer">Customer</option>
                </select>
              </div>

              {regRole === 'customer' && (
                <div>
                  <label htmlFor="reg-subject-id" className="block text-xs font-semibold text-[var(--text-primary)] mb-1">
                    Dataset Subject ID
                  </label>
                  {datasetUsers.length > 0 ? (
                    <select
                      id="reg-subject-id"
                      value={regSubjectId}
                      onChange={(e) => setRegSubjectId(e.target.value)}
                      required
                      className="cg-input w-full rounded-xl px-3 py-2 text-xs font-mono"
                    >
                      {datasetUsers.map((u) => (
                        <option key={u.id} value={u.id}>
                          {u.id}{u.name ? ` — ${u.name}` : ''}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      id="reg-subject-id"
                      type="text"
                      value={regSubjectId}
                      onChange={(e) => setRegSubjectId(e.target.value)}
                      placeholder="Enter existing user_id from dataset"
                      required
                      className="cg-input w-full rounded-xl px-3 py-2 text-xs font-mono"
                    />
                  )}
                </div>
              )}

              <div>
                <label htmlFor="reg-password" className="block text-xs font-semibold text-[var(--text-primary)] mb-1">
                  Password
                </label>
                <div className="relative">
                  <input
                    id="reg-password"
                    type={showRegPassword ? 'text' : 'password'}
                    autoComplete="new-password"
                    maxLength={128}
                    value={regPassword}
                    onChange={(e) => setRegPassword(e.target.value)}
                    placeholder="Min 8 chars, A–Z, a–z, 0–9, symbol"
                    required
                    className="cg-input w-full rounded-xl pl-3.5 pr-10 py-2 text-sm"
                  />
                  <button
                    type="button"
                    onClick={() => setShowRegPassword((v) => !v)}
                    aria-label={showRegPassword ? 'Hide password' : 'Show password'}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                  >
                    {showRegPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                  </button>
                </div>

                {/* Live Password Strength & Constraints */}
                {regPassword.length > 0 && (
                  <div className="mt-2 space-y-1.5">
                    <div className="h-1.5 rounded-full bg-[var(--bg-subtle)] overflow-hidden">
                      <div
                        className={`h-full rounded-full transition-all duration-200 ${strengthBarColor}`}
                        style={{ width: `${(passwordPassedCount / passwordRules.length) * 100}%` }}
                      />
                    </div>
                    <ul className="grid grid-cols-1 gap-0.5 text-[11px]">
                      {passwordRules.map((rule) => (
                        <li
                          key={rule.key}
                          className={`flex items-center gap-1.5 ${
                            rule.passed
                              ? 'text-[#16A34A] dark:text-emerald-400'
                              : 'text-[var(--text-muted)]'
                          }`}
                        >
                          <Check size={12} className={rule.passed ? 'opacity-100' : 'opacity-30'} />
                          <span>{rule.label}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>

              <div>
                <label htmlFor="reg-confirm" className="block text-xs font-semibold text-[var(--text-primary)] mb-1">
                  Confirm Password
                </label>
                <input
                  id="reg-confirm"
                  type={showRegPassword ? 'text' : 'password'}
                  autoComplete="new-password"
                  maxLength={128}
                  value={regConfirmPassword}
                  onChange={(e) => setRegConfirmPassword(e.target.value)}
                  placeholder="Re-enter password"
                  required
                  className="cg-input w-full rounded-xl px-3.5 py-2 text-sm"
                />
                {regConfirmPassword.length > 0 && regConfirmPassword !== regPassword && (
                  <p className="text-[11px] text-[#EF4444] mt-1">Passwords do not match.</p>
                )}
              </div>

              <Button
                type="submit"
                variant="cyan"
                size="lg"
                loading={submitting}
                disabled={
                  regPassword.length > 0 &&
                  (!allPasswordRulesPassed || !emailValid || regConfirmPassword !== regPassword)
                }
                leftIcon={<UserPlus size={16} />}
                className="w-full"
              >
                {submitting ? 'Creating Account...' : 'Create Account'}
              </Button>

              <p className="text-center text-xs text-[var(--text-secondary)] pt-0.5">
                Already have an account?{' '}
                <button
                  type="button"
                  onClick={() => switchMode('login')}
                  className="font-semibold text-[#0891B2] dark:text-[#22D3EE] hover:underline cursor-pointer"
                >
                  Sign in
                </button>
              </p>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
