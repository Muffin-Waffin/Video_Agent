import { useCallback, useEffect, useState } from 'react';
import {
  Check,
  CheckCircle2,
  Clapperboard,
  Copy,
  ExternalLink,
  Eye,
  EyeOff,
  Film,
  Flag,
  FolderKanban,
  KeyRound,
  Loader2,
  LogOut,
  Pencil,
  PencilLine,
  Plus,
  RefreshCw,
  Search,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  Volume2,
  Wand2,
  XCircle,
} from 'lucide-react';
import {
  api,
  API_BASE,
  AuthConfig,
  AuthUser,
  clearBearerToken,
  getBearerToken,
  getLocalElevenLabsKey,
  getLocalGeminiKey,
  mediaUrl,
  RunRecord,
  RunStatus,
  setBearerToken,
  StoryItem,
} from './api';

const IDEA_CHIPS = [
  'Why manhole covers are round',
  'How the 1904 Olympic marathon went completely off the rails',
  'Why blowing into game cartridges actually damaged them',
  'The $125M Mars orbiter lost to a unit conversion bug',
];

function StatusBadge({ status }: { status: RunStatus }) {
  const config: Record<RunStatus, { label: string; classes: string; pulse?: boolean }> = {
    running: {
      label: 'Generating',
      classes: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
      pulse: true,
    },
    waiting_hitl: {
      label: 'Needs Review',
      classes: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
      pulse: true,
    },
    completed: {
      label: 'Completed',
      classes: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
    },
    error: {
      label: 'Failed',
      classes: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
    },
  };
  const c = config[status] || config.running;
  return (
    <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium border ${c.classes}`}>
      {c.pulse && <span className="w-1.5 h-1.5 rounded-full bg-current animate-pulse" />}
      {c.label}
    </span>
  );
}

function PipelineStages({ run }: { run: RunRecord }) {
  const res = run.result || {};
  const stages = [
    { key: 'script', label: 'Script', done: Boolean(res.title || res.story_id) },
    { key: 'audio', label: 'Voice & Timings', done: Boolean(res.audio_path || res.characters_tsx_path) },
    { key: 'chars', label: 'Characters', done: Boolean(res.characters_tsx_path) },
    { key: 'shots', label: 'Shots & Review', done: run.status === 'completed' || Boolean(res.full_comp_id) },
    { key: 'final', label: 'Final Video', done: run.status === 'completed' },
  ];

  const activeIdx = stages.findIndex((s) => !s.done);

  return (
    <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
      {stages.map((s, idx) => {
        const isCurrent = run.status !== 'completed' && run.status !== 'error' && idx === activeIdx;
        return (
          <div
            key={s.key}
            className={`rounded-xl px-3 py-2 border text-xs flex items-center gap-2 transition ${s.done
              ? 'bg-emerald-500/10 border-emerald-500/25 text-emerald-300'
              : isCurrent
                ? 'bg-indigo-500/15 border-indigo-400/40 text-indigo-200'
                : 'bg-white/[0.02] border-white/8 text-slate-500'
              }`}
          >
            {s.done ? (
              <CheckCircle2 className="w-3.5 h-3.5 shrink-0 text-emerald-400" />
            ) : isCurrent ? (
              <Loader2 className="w-3.5 h-3.5 shrink-0 animate-spin text-indigo-400" />
            ) : (
              <span className="w-3.5 h-3.5 rounded-full border border-current shrink-0 opacity-40" />
            )}
            <span className="truncate font-medium">{s.label}</span>
          </div>
        );
      })}
    </div>
  );
}

function getThreadFromUrl(): string | null {
  const params = new URLSearchParams(window.location.search);
  return params.get('thread');
}

function groupRunsByDate(runs: RunRecord[]): { label: string; items: RunRecord[] }[] {
  const now = new Date();
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const yesterdayStart = todayStart - 86_400_000;
  const weekStart = todayStart - 7 * 86_400_000;

  const groups: Record<string, RunRecord[]> = {
    Today: [],
    Yesterday: [],
    'Previous 7 Days': [],
    Older: [],
  };

  for (const r of runs) {
    const ts = new Date(r.created_at).getTime();
    if (ts >= todayStart) groups.Today.push(r);
    else if (ts >= yesterdayStart) groups.Yesterday.push(r);
    else if (ts >= weekStart) groups['Previous 7 Days'].push(r);
    else groups.Older.push(r);
  }

  return Object.entries(groups)
    .filter(([, items]) => items.length > 0)
    .map(([label, items]) => ({ label, items }));
}

export default function App() {
  const [authLoading, setAuthLoading] = useState(true);
  const [authConfig, setAuthConfig] = useState<AuthConfig | null>(null);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [authError, setAuthError] = useState<string | null>(null);
  const [guestBusy, setGuestBusy] = useState(false);

  const [tab, setTab] = useState<'studio' | 'gallery' | 'config'>('studio');
  const [backendOk, setBackendOk] = useState<boolean | null>(null);
  const [runs, setRuns] = useState<RunRecord[]>([]);
  const [selectedThreadId, setSelectedThreadId] = useState<string | null>(() => getThreadFromUrl());
  const [activeRun, setActiveRun] = useState<RunRecord | null>(null);
  const [stories, setStories] = useState<StoryItem[]>([]);
  const [threadSearch, setThreadSearch] = useState('');
  const [editingThreadId, setEditingThreadId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState('');

  // Composer state
  const [topic, setTopic] = useState('');
  const [limitShots, setLimitShots] = useState(false);
  const [maxShots, setMaxShots] = useState(3);
  const [skipAudio, setSkipAudio] = useState(false);
  const [skipRender, setSkipRender] = useState(false);
  const [autoApprove, setAutoApprove] = useState(false);
  const [showOptions, setShowOptions] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  // HITL & Artifacts state
  const [feedback, setFeedback] = useState('');
  const [hitlBusy, setHitlBusy] = useState(false);
  const [artifactTab, setArtifactTab] = useState<string>('');
  const [copied, setCopied] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  // Local browser-only API keys (Gemini & ElevenLabs)
  const [localGeminiKey, setLocalGeminiKey] = useState<string>(() => getLocalGeminiKey() || '');
  const [localElevenLabsKey, setLocalElevenLabsKey] = useState<string>(() => getLocalElevenLabsKey() || '');
  const [showEnvValue, setShowEnvValue] = useState(false);
  const [hasSavedEnv, setHasSavedEnv] = useState<boolean>(() =>
    Boolean(getLocalGeminiKey() || getLocalElevenLabsKey())
  );

  const notify = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(null), 3200);
  }, []);

  const fetchRuns = useCallback(async (autoSelect = false) => {
    try {
      const list = await api.listRuns();
      setRuns(list);
      if (autoSelect && !selectedThreadId && list.length > 0) {
        setSelectedThreadId(list[0].thread_id);
      }
    } catch {
      // handled by health badge
    }
  }, [selectedThreadId]);

  const fetchActiveRun = useCallback(async (threadId: string) => {
    try {
      const detail = await api.getRun(threadId);
      setActiveRun(detail);
      const keys = Object.keys(detail.artifacts || {}).filter(
        (k) => k !== 'global.conf' && k !== 'registry.json'
      );
      if (keys.length > 0 && (!artifactTab || !keys.includes(artifactTab))) {
        setArtifactTab(keys[0]);
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to load run');
    }
  }, [artifactTab, notify]);

  const fetchStories = useCallback(async () => {
    try {
      const list = await api.listStories();
      setStories(list);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to load gallery');
    }
  }, [notify]);

  useEffect(() => {
    const hash = window.location.hash;
    if (hash) {
      const params = new URLSearchParams(hash.slice(1));
      const token = params.get('access_token');
      const err = params.get('auth_error');
      if (token) {
        setBearerToken(token);
      }
      if (err) {
        setAuthError(`Google sign-in failed: ${err}`);
      }
      window.history.replaceState(null, '', window.location.pathname + window.location.search);
    }

    api.health()
      .then(() => setBackendOk(true))
      .catch(() => setBackendOk(false));

    api.authConfig()
      .then((cfg) => setAuthConfig(cfg))
      .catch(() => setAuthConfig({ google_configured: false }));

    if (!getBearerToken()) {
      setAuthLoading(false);
      return;
    }

    api.me()
      .then((u) => setUser(u))
      .catch(() => {
        clearBearerToken();
        setUser(null);
      })
      .finally(() => setAuthLoading(false));
  }, []);

  useEffect(() => {
    if (user) {
      fetchRuns(true);
    }
  }, [user, fetchRuns]);

  const selectThread = useCallback((threadId: string | null) => {
    setSelectedThreadId(threadId);
    const url = new URL(window.location.href);
    if (threadId) {
      url.searchParams.set('thread', threadId);
    } else {
      url.searchParams.delete('thread');
    }
    window.history.pushState({}, '', url.toString());
  }, []);

  useEffect(() => {
    const onPopState = () => {
      setSelectedThreadId(getThreadFromUrl());
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  useEffect(() => {
    if (!selectedThreadId) {
      setActiveRun(null);
      return;
    }
    fetchActiveRun(selectedThreadId);
  }, [selectedThreadId, fetchActiveRun]);

  useEffect(() => {
    const anyRunning = runs.some((r) => r.status === 'running') || activeRun?.status === 'running';
    if (!anyRunning) return;
    const timer = setInterval(() => {
      fetchRuns(false);
      if (selectedThreadId) fetchActiveRun(selectedThreadId);
    }, 2500);
    return () => clearInterval(timer);
  }, [runs, activeRun, selectedThreadId, fetchRuns, fetchActiveRun]);

  async function handleStartRun(e: React.FormEvent) {
    e.preventDefault();
    if (!topic.trim() || submitting) return;
    setSubmitting(true);
    try {
      const res = await api.startRun({
        topic: topic.trim(),
        max_shots: limitShots ? maxShots : null,
        skip_audio: skipAudio,
        skip_render: skipRender,
        auto_approve: autoApprove,
      });
      setTopic('');
      selectThread(res.thread_id);
      setTab('studio');
      notify('Pipeline started!');
      await fetchRuns(false);
      await fetchActiveRun(res.thread_id);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to start run');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleHitl(decision: 'approve' | 'revise' | 'finish') {
    if (!selectedThreadId || hitlBusy) return;
    setHitlBusy(true);
    try {
      await api.submitHitl(
        selectedThreadId,
        decision,
        decision === 'revise' ? feedback.trim() || 'Improve visual clarity and timing.' : undefined
      );
      setFeedback('');
      notify(`Submitted: ${decision}`);
      await fetchRuns(false);
      await fetchActiveRun(selectedThreadId);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'HITL submission failed');
    } finally {
      setHitlBusy(false);
    }
  }

  async function handleDeleteRun(threadId: string) {
    try {
      await api.deleteRun(threadId);
      if (selectedThreadId === threadId) {
        selectThread(null);
        setActiveRun(null);
      }
      notify('Thread deleted');
      await fetchRuns(true);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Delete failed');
    }
  }

  async function handleRenameThread(threadId: string) {
    const trimmed = editingTitle.trim();
    if (!trimmed) {
      setEditingThreadId(null);
      return;
    }
    try {
      await api.renameRun(threadId, trimmed);
      setEditingThreadId(null);
      await fetchRuns(false);
      if (selectedThreadId === threadId) {
        await fetchActiveRun(threadId);
      }
      notify('Thread renamed');
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Rename failed');
    }
  }

  async function handleLaunchRemotion() {
    try {
      const res = await api.launchRemotion();
      notify(`Remotion Studio launching at ${res.url}`);
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Failed to launch Remotion Studio');
    }
  }

  function handleCopyArtifact(content: string) {
    navigator.clipboard.writeText(content);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  async function handleGuestLogin() {
    if (guestBusy) return;
    setGuestBusy(true);
    setAuthError(null);
    try {
      const res = await api.guestLogin();
      setBearerToken(res.access_token);
      setUser(res.user);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : 'Guest sign-in failed.');
    } finally {
      setGuestBusy(false);
    }
  }

  async function handleLogout() {
    try {
      await api.logout();
    } catch {
      // ignore
    }
    clearBearerToken();
    setUser(null);
    setRuns([]);
    setSelectedThreadId(null);
    setActiveRun(null);
    setStories([]);
  }

  const approvedShots = activeRun?.result?.approved_shots || [];
  const totalPlanned = activeRun?.result?.total_planned_shots || 0;
  const previewVideoUrl =
    mediaUrl(activeRun?.result?.final_mp4_url) ||
    mediaUrl(activeRun?.interrupt?.mp4_url) ||
    null;
  const previewStillUrl = mediaUrl(activeRun?.interrupt?.still_url);

  if (authLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="flex items-center gap-2.5 text-sm text-slate-300">
          <Loader2 className="w-5 h-5 animate-spin text-indigo-400" />
          Loading Video Agent Studio...
        </div>
      </div>
    );
  }

  if (!user) {
    return (
      <div className="min-h-screen flex items-center justify-center p-6">
        <div className="w-full max-w-md rounded-3xl bg-[#0f1422]/90 backdrop-blur-xl border border-white/10 p-8 shadow-2xl space-y-6 text-center">
          <div className="mx-auto w-14 h-14 rounded-2xl bg-gradient-to-br from-indigo-500 via-violet-500 to-fuchsia-500 flex items-center justify-center shadow-lg shadow-indigo-500/30">
            <Clapperboard className="w-7 h-7 text-white" />
          </div>
          <div className="space-y-1.5">
            <h1 className="text-2xl font-bold tracking-tight text-white">Video Agent Studio</h1>
            <p className="text-sm text-slate-400">
              Sign in with Google to generate and manage your animated shorts.
            </p>
          </div>

          {authError && (
            <div className="rounded-xl bg-rose-500/10 border border-rose-500/30 p-3 text-xs text-rose-300">
              {authError}
            </div>
          )}

          {authConfig && !authConfig.google_configured && (
            <div className="rounded-xl bg-amber-500/10 border border-amber-500/30 p-3 text-xs text-amber-200 text-left">
              Google OAuth is not configured on the backend yet. Add{' '}
              <code className="text-amber-100">GOOGLE_CLIENT_ID</code> and{' '}
              <code className="text-amber-100">GOOGLE_CLIENT_SECRET</code> to your{' '}
              <code className="text-amber-100">.env</code> file and restart the server.
            </div>
          )}

          <a
            href={`${API_BASE}/api/auth/google/login`}
            className="w-full inline-flex items-center justify-center gap-3 px-5 py-3 rounded-xl bg-white hover:bg-slate-100 text-slate-900 font-semibold text-sm shadow-lg transition"
          >
            <svg className="w-5 h-5" viewBox="0 0 24 24" aria-hidden="true">
              <path
                fill="#4285F4"
                d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z"
              />
              <path
                fill="#34A853"
                d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z"
              />
              <path
                fill="#FBBC05"
                d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z"
              />
              <path
                fill="#EA4335"
                d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z"
              />
            </svg>
            Continue with Google
          </a>

          <div className="flex items-center gap-3 text-[11px] text-slate-500">
            <div className="h-px flex-1 bg-white/10" />
            <span>or</span>
            <div className="h-px flex-1 bg-white/10" />
          </div>

          <button
            type="button"
            disabled={guestBusy}
            onClick={handleGuestLogin}
            className="w-full inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-xl bg-white/5 hover:bg-white/10 disabled:opacity-50 text-slate-200 font-medium text-sm border border-white/10 transition cursor-pointer"
          >
            {guestBusy && <Loader2 className="w-4 h-4 animate-spin" />}
            Continue as Guest
          </button>

          <p className="text-[11px] text-slate-500">
            Authenticated via Google OAuth 2.0 + Bearer token sessions.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen flex flex-col lg:flex-row">
      {/* Sidebar */}
      <aside className="w-full lg:w-72 shrink-0 bg-[#0b0e18]/85 backdrop-blur-xl border-b lg:border-b-0 lg:border-r border-white/10 flex flex-col justify-between p-4">
        <div className="space-y-6">
          {/* Brand */}
          <div className="flex items-center justify-between px-1">
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-indigo-500 via-violet-500 to-fuchsia-500 flex items-center justify-center shadow-lg shadow-indigo-500/25">
                <Clapperboard className="w-4.5 h-4.5 text-white" />
              </div>
              <div>
                <div className="text-sm font-semibold tracking-tight text-white">Video Agent</div>
                <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${backendOk === true
                      ? 'bg-emerald-400'
                      : backendOk === false
                        ? 'bg-rose-400'
                        : 'bg-slate-500'
                      }`}
                  />
                  {backendOk === true ? 'Engine Ready' : backendOk === false ? 'Backend Offline' : 'Connecting...'}
                </div>
              </div>
            </div>
          </div>

          {/* Primary Action & Nav */}
          <div className="space-y-1">
            <button
              onClick={() => {
                setTab('studio');
                selectThread(null);
                setActiveRun(null);
              }}
              className="w-full flex items-center justify-center gap-2 px-3 py-2.5 rounded-xl bg-gradient-to-r from-indigo-500 to-violet-600 hover:from-indigo-400 hover:to-violet-500 text-white text-sm font-medium shadow-lg shadow-indigo-500/20 transition cursor-pointer mb-3"
            >
              <Plus className="w-4 h-4" />
              New Thread
            </button>

            <button
              onClick={() => setTab('studio')}
              className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-sm font-medium transition cursor-pointer ${tab === 'studio' ? 'bg-white/10 text-white' : 'text-slate-400 hover:text-slate-200 hover:bg-white/5'
                }`}
            >
              <Sparkles className="w-4 h-4 text-indigo-400" />
              Studio
            </button>
            <button
              onClick={() => {
                setTab('gallery');
                fetchStories();
              }}
              className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-sm font-medium transition cursor-pointer ${tab === 'gallery' ? 'bg-white/10 text-white' : 'text-slate-400 hover:text-slate-200 hover:bg-white/5'
                }`}
            >
              <FolderKanban className="w-4 h-4 text-violet-400" />
              Stories Gallery
            </button>
            <button
              onClick={handleLaunchRemotion}
              className="w-full flex items-center justify-between px-3 py-2 rounded-xl text-sm font-medium text-slate-400 hover:text-slate-200 hover:bg-white/5 transition cursor-pointer"
            >
              <span className="flex items-center gap-2.5">
                <Film className="w-4 h-4 text-fuchsia-400" />
                Remotion Studio
              </span>
              <ExternalLink className="w-3.5 h-3.5 opacity-60" />
            </button>
          </div>

          {/* Threads */}
          <div className="space-y-2">
            <div className="flex items-center justify-between px-2">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Threads
              </span>
              <span className="text-[11px] text-slate-600">{runs.length}</span>
            </div>

            {runs.length > 0 && (
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  type="text"
                  value={threadSearch}
                  onChange={(e) => setThreadSearch(e.target.value)}
                  placeholder="Search threads..."
                  className="w-full rounded-lg bg-white/[0.04] border border-white/10 pl-8 pr-2.5 py-1.5 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:ring-1 focus:ring-indigo-500/50"
                />
              </div>
            )}

            <div className="space-y-3 max-h-[42vh] overflow-y-auto pr-1">
              {runs.length === 0 ? (
                <div className="text-xs text-slate-500 px-2 py-2">No threads yet.</div>
              ) : (
                (() => {
                  const q = threadSearch.trim().toLowerCase();
                  const filtered = q
                    ? runs.filter(
                      (r) =>
                        r.topic.toLowerCase().includes(q) ||
                        (r.result?.title || '').toLowerCase().includes(q)
                    )
                    : runs;
                  if (filtered.length === 0) {
                    return <div className="text-xs text-slate-500 px-2 py-2">No matching threads.</div>;
                  }
                  return groupRunsByDate(filtered).map((group) => (
                    <div key={group.label} className="space-y-1">
                      <div className="px-2 text-[10px] font-medium uppercase tracking-wider text-slate-500">
                        {group.label}
                      </div>
                      {group.items.map((r) => {
                        const isActive = tab === 'studio' && selectedThreadId === r.thread_id;
                        const dotColor =
                          r.status === 'completed'
                            ? 'bg-emerald-400'
                            : r.status === 'waiting_hitl'
                              ? 'bg-amber-400'
                              : r.status === 'error'
                                ? 'bg-rose-400'
                                : 'bg-sky-400 animate-pulse';

                        if (editingThreadId === r.thread_id) {
                          return (
                            <input
                              key={r.thread_id}
                              autoFocus
                              value={editingTitle}
                              onChange={(e) => setEditingTitle(e.target.value)}
                              onBlur={() => handleRenameThread(r.thread_id)}
                              onKeyDown={(e) => {
                                if (e.key === 'Enter') handleRenameThread(r.thread_id);
                                if (e.key === 'Escape') setEditingThreadId(null);
                              }}
                              className="w-full rounded-xl bg-black/50 border border-indigo-400/50 px-2.5 py-1.5 text-xs text-white focus:outline-none"
                            />
                          );
                        }

                        return (
                          <div
                            key={r.thread_id}
                            className={`group flex items-center gap-1.5 rounded-xl px-2.5 py-2 text-xs transition ${isActive
                              ? 'bg-indigo-500/15 border border-indigo-400/30 text-white'
                              : 'text-slate-300 hover:bg-white/5 border border-transparent'
                              }`}
                          >
                            <button
                              onClick={() => {
                                setTab('studio');
                                selectThread(r.thread_id);
                              }}
                              className="flex items-center gap-2.5 flex-1 min-w-0 text-left cursor-pointer"
                            >
                              <span className={`w-2 h-2 rounded-full shrink-0 ${dotColor}`} />
                              <span className="truncate flex-1">{r.topic}</span>
                            </button>
                            <div className="hidden group-hover:flex items-center gap-0.5 shrink-0">
                              <button
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setEditingThreadId(r.thread_id);
                                  setEditingTitle(r.topic);
                                }}
                                title="Rename thread"
                                className="p-1 rounded hover:bg-white/10 text-slate-400 hover:text-white cursor-pointer"
                              >
                                <Pencil className="w-3 h-3" />
                              </button>
                              <button
                                onClick={(e) => {
                                  e.stopPropagation();
                                  handleDeleteRun(r.thread_id);
                                }}
                                title="Delete thread"
                                className="p-1 rounded hover:bg-rose-500/20 text-slate-400 hover:text-rose-300 cursor-pointer"
                              >
                                <Trash2 className="w-3 h-3" />
                              </button>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  ));
                })()
              )}
            </div>
          </div>
        </div>

        <div className="pt-4 mt-4 border-t border-white/10 space-y-2.5">
          <button
            onClick={() => setTab('config')}
            className={`w-full flex items-center justify-between px-3 py-2 rounded-xl text-sm font-medium transition cursor-pointer ${tab === 'config'
              ? 'bg-white/10 text-white'
              : 'text-slate-400 hover:text-slate-200 hover:bg-white/5'
              }`}
          >
            <span className="flex items-center gap-2.5">
              <Settings className="w-4 h-4 text-emerald-400" />
              Config
            </span>
            {hasSavedEnv && (
              <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                Local
              </span>
            )}
          </button>

          <div className="flex items-center justify-between gap-2 px-1 pt-1">
            <div className="flex items-center gap-2.5 min-w-0">
              {user.picture ? (
                <img
                  src={user.picture}
                  alt={user.name || user.email}
                  className="w-7 h-7 rounded-full border border-white/15 shrink-0"
                  referrerPolicy="no-referrer"
                />
              ) : (
                <div className="w-7 h-7 rounded-full bg-indigo-500/30 border border-indigo-400/30 flex items-center justify-center text-xs font-semibold text-indigo-200 shrink-0">
                  {(user.name || user.email).slice(0, 1).toUpperCase()}
                </div>
              )}
              <div className="min-w-0">
                <div className="text-xs font-medium text-slate-200 truncate">
                  {user.name || user.email}
                </div>
                <div className="text-[10px] text-slate-500 truncate">{user.email}</div>
              </div>
            </div>
            <button
              onClick={handleLogout}
              title="Sign out"
              className="p-1.5 rounded-lg text-slate-400 hover:text-rose-300 hover:bg-white/5 transition cursor-pointer shrink-0"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Main Workspace */}
      <main className="flex-1 p-5 lg:p-8 max-w-6xl w-full mx-auto">
        {tab === 'studio' ? (
          <div className="space-y-6">
            {/* Composer */}
            <form
              onSubmit={handleStartRun}
              className="rounded-2xl bg-[#0f1422]/80 backdrop-blur-xl border border-white/10 p-5 shadow-2xl shadow-black/40 space-y-4"
            >
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-base font-semibold text-white">Create an Animated Short</h2>
                  <p className="text-xs text-slate-400">
                    Generate the Video
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setShowOptions((v) => !v)}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white/5 hover:bg-white/10 text-xs text-slate-300 border border-white/10 transition cursor-pointer"
                >
                  <SlidersHorizontal className="w-3.5 h-3.5" />
                  Options
                </button>
              </div>

              <textarea
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                rows={3}
                placeholder="Describe your video idea or true story..."
                className="w-full rounded-xl bg-black/35 border border-white/10 px-4 py-3 text-sm text-white placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/60 resize-none"
                required
              />

              {/* Idea chips */}
              {!topic && (
                <div className="flex flex-wrap gap-1.5">
                  {IDEA_CHIPS.map((idea) => (
                    <button
                      key={idea}
                      type="button"
                      onClick={() => setTopic(idea)}
                      className="text-[11px] px-2.5 py-1 rounded-full bg-white/[0.04] hover:bg-indigo-500/20 text-slate-300 hover:text-indigo-200 border border-white/10 transition cursor-pointer"
                    >
                      {idea}
                    </button>
                  ))}
                </div>
              )}

              {showOptions && (
                <div className="flex flex-wrap items-center gap-5 pt-2 border-t border-white/10 text-xs text-slate-300">
                  <label className="inline-flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={limitShots}
                      onChange={(e) => setLimitShots(e.target.checked)}
                      className="rounded bg-slate-800 border-white/20 text-indigo-500"
                    />
                    <span>Limit shots</span>
                    <input
                      type="number"
                      min={1}
                      max={50}
                      value={maxShots}
                      disabled={!limitShots}
                      onChange={(e) => setMaxShots(Number(e.target.value))}
                      className="w-16 rounded-lg bg-black/40 border border-white/10 px-2 py-1 text-xs text-white disabled:opacity-40"
                    />
                  </label>
                  <label className="inline-flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={skipAudio}
                      onChange={(e) => setSkipAudio(e.target.checked)}
                      className="rounded bg-slate-800 border-white/20 text-indigo-500"
                    />
                    <span>Skip audio</span>
                  </label>
                  <label className="inline-flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={skipRender}
                      onChange={(e) => setSkipRender(e.target.checked)}
                      className="rounded bg-slate-800 border-white/20 text-indigo-500"
                    />
                    <span>Skip MP4 render</span>
                  </label>
                  <label className="inline-flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={autoApprove}
                      onChange={(e) => setAutoApprove(e.target.checked)}
                      className="rounded bg-slate-800 border-white/20 text-indigo-500"
                    />
                    <span>Auto-approve shots</span>
                  </label>
                </div>
              )}

              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={submitting || !topic.trim()}
                  className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-gradient-to-r from-indigo-500 to-violet-600 hover:from-indigo-400 hover:to-violet-500 disabled:opacity-50 text-white text-sm font-semibold shadow-lg shadow-indigo-500/25 transition cursor-pointer"
                >
                  {submitting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Wand2 className="w-4 h-4" />}
                  Generate Video
                </button>
              </div>
            </form>

            {/* Active Run Workspace */}
            {activeRun && (
              <div className="space-y-5">
                {/* Header & Stages */}
                <div className="rounded-2xl bg-[#0f1422]/80 backdrop-blur-xl border border-white/10 p-5 space-y-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="flex items-center gap-2.5 flex-wrap">
                        <h3 className="text-lg font-semibold text-white">
                          {activeRun.result?.title || activeRun.topic}
                        </h3>
                        <StatusBadge status={activeRun.status} />
                      </div>
                      <div className="text-xs text-slate-400 mt-1 flex flex-wrap gap-3">
                        <span>
                          Story: <code className="text-slate-300">{activeRun.story_id || 'initializing...'}</code>
                        </span>
                        <span>
                          Shots: <strong className="text-slate-200">{approvedShots.length}/{totalPlanned || '?'}</strong>
                        </span>
                        {activeRun.result?.audio_duration && (
                          <span>
                            Audio: <strong className="text-slate-200">{Number(activeRun.result.audio_duration).toFixed(1)}s</strong>
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => fetchActiveRun(activeRun.thread_id)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white/5 hover:bg-white/10 text-xs text-slate-200 border border-white/10 transition cursor-pointer"
                      >
                        <RefreshCw className="w-3.5 h-3.5" />
                        Refresh
                      </button>
                      <button
                        onClick={() => handleDeleteRun(activeRun.thread_id)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-500/10 hover:bg-rose-500/20 text-xs text-rose-300 border border-rose-500/25 transition cursor-pointer"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                        Delete
                      </button>
                    </div>
                  </div>

                  <PipelineStages run={activeRun} />

                  {activeRun.status === 'error' && (() => {
                    const errText = activeRun.error || 'Unknown pipeline error.';
                    const isQuotaError = /exhausted|quota|rate[- ]?limit|429|resource_exhausted|credit/i.test(errText);
                    return (
                      <div className="rounded-xl bg-rose-500/10 border border-rose-500/30 p-3.5 text-xs text-rose-200 space-y-2.5">
                        <div className="flex items-start gap-2.5">
                          <XCircle className="w-4 h-4 shrink-0 mt-0.5 text-rose-400" />
                          <div className="space-y-1">
                            {isQuotaError && (
                              <div className="font-semibold text-rose-300">
                                API key exhausted — add a new key or try again later.
                              </div>
                            )}
                            <div className="text-rose-200/90">{errText}</div>
                          </div>
                        </div>
                        {isQuotaError && (
                          <div>
                            <button
                              type="button"
                              onClick={() => setTab('config')}
                              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-500/20 hover:bg-rose-500/30 text-rose-100 font-medium border border-rose-400/30 transition cursor-pointer"
                            >
                              <KeyRound className="w-3.5 h-3.5" />
                              Add New API Key in Config →
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })()}
                </div>

                {/* HITL Review + 9:16 Preview Split */}
                {(activeRun.status === 'waiting_hitl' || previewVideoUrl || activeRun.result?.audio_url) && (
                  <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
                    {/* Left: HITL Controls or Audio/Summary */}
                    <div className="lg:col-span-7 space-y-5">
                      {activeRun.status === 'waiting_hitl' && activeRun.interrupt && (
                        <div className="rounded-2xl border border-amber-400/35 bg-gradient-to-b from-amber-500/10 to-[#0f1422]/90 p-5 space-y-4 shadow-xl">
                          <div className="flex items-center justify-between flex-wrap gap-2">
                            <span className="text-sm font-semibold text-amber-300">
                              Shot {activeRun.interrupt.shot_index} of {activeRun.interrupt.total_shots} · {activeRun.interrupt.beat_name}
                            </span>
                            <code className="text-[11px] text-slate-400 bg-black/30 px-2 py-0.5 rounded">
                              {activeRun.interrupt.comp_id}
                            </code>
                          </div>

                          <blockquote className="border-l-2 border-indigo-400 bg-black/30 rounded-r-xl px-4 py-3 text-sm text-slate-200 leading-relaxed">
                            “{activeRun.interrupt.narration}”
                          </blockquote>

                          <input
                            type="text"
                            value={feedback}
                            onChange={(e) => setFeedback(e.target.value)}
                            placeholder="Optional revision notes (e.g. zoom closer, brighten sky)..."
                            className="w-full rounded-xl bg-black/40 border border-white/10 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-amber-400/50"
                          />

                          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                            <button
                              disabled={hitlBusy}
                              onClick={() => handleHitl('approve')}
                              className="inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white text-sm font-semibold transition cursor-pointer"
                            >
                              <Check className="w-4 h-4" />
                              Approve & Next
                            </button>
                            <button
                              disabled={hitlBusy}
                              onClick={() => handleHitl('revise')}
                              className="inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-xl bg-amber-600 hover:bg-amber-500 disabled:opacity-50 text-white text-sm font-semibold transition cursor-pointer"
                            >
                              <PencilLine className="w-4 h-4" />
                              Revise Shot
                            </button>
                            <button
                              disabled={hitlBusy}
                              onClick={() => handleHitl('finish')}
                              className="inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-xl bg-white/10 hover:bg-white/20 disabled:opacity-50 text-white text-sm font-semibold border border-white/10 transition cursor-pointer"
                            >
                              <Flag className="w-4 h-4" />
                              Finish Now
                            </button>
                          </div>
                        </div>
                      )}

                      {activeRun.result?.audio_url && (
                        <div className="rounded-2xl bg-[#0f1422]/80 border border-white/10 p-5 space-y-3">
                          <div className="flex items-center gap-2 text-sm font-semibold text-white">
                            <Volume2 className="w-4 h-4 text-indigo-400" />
                            Kokoro Narration Audio
                          </div>
                          <audio
                            src={mediaUrl(activeRun.result.audio_url) || undefined}
                            controls
                            className="w-full"
                          />
                        </div>
                      )}

                      {approvedShots.length > 0 && (
                        <div className="rounded-2xl bg-[#0f1422]/80 border border-white/10 p-5 space-y-3">
                          <div className="text-sm font-semibold text-white">
                            Approved Shots ({approvedShots.length})
                          </div>
                          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                            {approvedShots.map((s) => {
                              const u = mediaUrl(s.mp4_url);
                              const stU = mediaUrl(s.still_url);
                              return (
                                <div
                                  key={s.shot_index}
                                  className="rounded-xl bg-black/30 border border-white/10 p-3 space-y-2"
                                >
                                  <div className="text-xs font-medium text-slate-200">
                                    Shot {s.shot_index} · {s.beat_name}
                                  </div>
                                  {u ? (
                                    <video src={u} controls className="w-full rounded-lg bg-black max-h-56" />
                                  ) : stU ? (
                                    <img src={stU} className="w-full rounded-lg object-contain max-h-56" />
                                  ) : (
                                    <div className="text-xs text-slate-500">Render skipped</div>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        </div>
                      )}
                    </div>

                    {/* Right: 9:16 Vertical Phone Preview */}
                    {(previewVideoUrl || previewStillUrl) && (
                      <div className="lg:col-span-5 flex justify-center">
                        <div className="w-full max-w-[300px] rounded-[2rem] border-4 border-slate-800 bg-black p-2 shadow-2xl shadow-indigo-950/40">
                          <div className="text-[10px] uppercase tracking-widest text-slate-500 text-center py-1">
                            9:16 Preview
                          </div>
                          {previewVideoUrl ? (
                            <video
                              src={previewVideoUrl}
                              controls
                              className="w-full aspect-[9/16] rounded-[1.4rem] bg-black object-cover"
                            />
                          ) : previewStillUrl ? (
                            <img
                              src={previewStillUrl}
                              alt="Shot still"
                              className="w-full aspect-[9/16] rounded-[1.4rem] bg-black object-cover"
                            />
                          ) : null}
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {/* Pipeline Artifacts (excluding global.conf and registry.json) */}
                {activeRun.artifacts &&
                  Object.keys(activeRun.artifacts).some(
                    (k) => k !== 'global.conf' && k !== 'registry.json'
                  ) && (
                    <div className="rounded-2xl bg-[#0f1422]/80 border border-white/10 p-5 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="text-sm font-semibold text-white">Script</div>
                        <div className="flex items-center gap-1.5 flex-wrap">
                          {Object.keys(activeRun.artifacts)
                            .filter((k) => k !== 'global.conf' && k !== 'registry.json')
                            .map((key) => (
                              <button
                                key={key}
                                onClick={() => setArtifactTab(key)}
                                className={`px-3 py-1 rounded-lg text-xs font-medium transition cursor-pointer ${artifactTab === key
                                  ? 'bg-indigo-600 text-white'
                                  : 'bg-white/5 text-slate-300 hover:bg-white/10'
                                  }`}
                              >
                                {key}
                              </button>
                            ))}
                          {artifactTab && activeRun.artifacts[artifactTab] && (
                            <button
                              onClick={() => handleCopyArtifact(activeRun.artifacts![artifactTab])}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white/5 hover:bg-white/10 text-xs text-slate-300 border border-white/10 transition cursor-pointer"
                            >
                              {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                              {copied ? 'Copied' : 'Copy'}
                            </button>
                          )}
                        </div>
                      </div>
                      {artifactTab && activeRun.artifacts[artifactTab] && (
                        <pre className="rounded-xl bg-black/50 border border-white/10 p-4 text-xs text-slate-300 overflow-x-auto max-h-96 leading-relaxed">
                          {activeRun.artifacts[artifactTab]}
                        </pre>
                      )}
                    </div>
                  )}
              </div>
            )}
          </div>
        ) : tab === 'gallery' ? (
          /* Stories Gallery */
          <div className="space-y-5">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-xl font-bold text-white">Stories Gallery</h2>
                <p className="text-xs text-slate-400">All videos generated in this session.</p>
              </div>
              <button
                onClick={fetchStories}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white/5 hover:bg-white/10 text-xs text-slate-200 border border-white/10 transition cursor-pointer"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Refresh
              </button>
            </div>

            {stories.length === 0 ? (
              <div className="rounded-2xl bg-[#0f1422]/80 border border-white/10 p-8 text-center text-sm text-slate-400">
                No stories yet. Switch to Studio and generate your first video!
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
                {stories.map((s) => {
                  const finalU = mediaUrl(s.final_mp4_url);
                  return (
                    <div
                      key={s.story_id}
                      className="rounded-2xl bg-[#0f1422]/80 border border-white/10 p-4 space-y-3 flex flex-col justify-between"
                    >
                      <div className="space-y-1.5">
                        <div className="flex items-start justify-between gap-2">
                          <div className="text-sm font-semibold text-white truncate">{s.story_id}</div>
                          <StatusBadge status={s.status} />
                        </div>
                        <p className="text-xs text-slate-400 line-clamp-2">{s.topic}</p>
                      </div>
                      {finalU ? (
                        <video src={finalU} controls className="w-full aspect-[9/16] rounded-xl bg-black object-cover" />
                      ) : (
                        <div className="w-full aspect-[9/16] rounded-xl bg-black/30 border border-white/5 flex items-center justify-center text-xs text-slate-500">
                          No final render yet
                        </div>
                      )}
                      <div className="text-[11px] text-slate-500 flex items-center justify-between">
                        <span>{s.shots.length} shot(s)</span>
                        <button
                          onClick={() => {
                            setTab('studio');
                            selectThread(s.thread_id);
                          }}
                          className="text-indigo-400 hover:text-indigo-300 font-medium cursor-pointer"
                        >
                          Open in Studio →
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        ) : (
          /* Browser-Local Config */
          <div className="max-w-2xl space-y-5">
            <div>
              <h2 className="text-xl font-bold text-white flex items-center gap-2">
                <KeyRound className="w-5 h-5 text-emerald-400" />
                Local Config
              </h2>
              <p className="text-xs text-slate-400 mt-1">
                Paste your own <code className="text-slate-300">.env</code> keys (<code className="text-slate-300">GEMINI_API_KEY</code> and <code className="text-slate-300">ELEVENLABS_API_KEY</code>) below.
              </p>
            </div>

            <div className="rounded-2xl bg-[#0f1422]/80 backdrop-blur-xl border border-white/10 p-5 space-y-4 shadow-xl">
              <div className="flex items-start gap-2.5 rounded-xl bg-emerald-500/10 border border-emerald-500/25 p-3.5 text-xs text-emerald-200">
                <ShieldCheck className="w-4 h-4 shrink-0 mt-0.5 text-emerald-400" />
                <span>
                  Stored only in your browser&apos;s <code className="text-emerald-100">localStorage</code> (never saved to the server or database). Used per-request in memory when you start or resume a run.
                </span>
              </div>

              <div className="space-y-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs text-slate-400">API Keys</span>
                  <button
                    type="button"
                    onClick={() => setShowEnvValue((v) => !v)}
                    className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-slate-200 cursor-pointer"
                  >
                    {showEnvValue ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                    {showEnvValue ? 'Hide' : 'Show'}
                  </button>
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-medium text-slate-300">
                      Gemini API Key
                    </label>
                    {getLocalGeminiKey() && (
                      <span className="text-[10px] text-emerald-400">Active</span>
                    )}
                  </div>
                  <input
                    type={showEnvValue ? 'text' : 'password'}
                    value={localGeminiKey}
                    onChange={(e) => setLocalGeminiKey(e.target.value)}
                    placeholder="AIza... (or GEMINI_API_KEY=...)"
                    className="w-full rounded-xl bg-black/40 border border-white/10 px-3.5 py-2.5 text-xs font-mono text-white placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/50"
                  />
                </div>

                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-medium text-slate-300">
                      ElevenLabs API Key <span className="text-slate-500 font-normal">(optional — uses ElevenLabs TTS when set)</span>
                    </label>
                    {getLocalElevenLabsKey() && (
                      <span className="text-[10px] text-emerald-400">Active</span>
                    )}
                  </div>
                  <input
                    type={showEnvValue ? 'text' : 'password'}
                    value={localElevenLabsKey}
                    onChange={(e) => setLocalElevenLabsKey(e.target.value)}
                    placeholder="sk_... (or ELEVENLABS_API_KEY=...)"
                    className="w-full rounded-xl bg-black/40 border border-white/10 px-3.5 py-2.5 text-xs font-mono text-white placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/50"
                  />
                </div>
              </div>

              <div className="flex items-center gap-2.5">
                <button
                  type="button"
                  onClick={() => {
                    const g = localGeminiKey.trim();
                    const el = localElevenLabsKey.trim();
                    if (!g && !el) {
                      notify('Enter a Gemini or ElevenLabs API key first');
                      return;
                    }
                    if (g) localStorage.setItem('video_agent_gemini_key', g);
                    else localStorage.removeItem('video_agent_gemini_key');

                    if (el) localStorage.setItem('video_agent_elevenlabs_key', el);
                    else localStorage.removeItem('video_agent_elevenlabs_key');

                    localStorage.removeItem('video_agent_gemini_env');
                    setHasSavedEnv(Boolean(g || el));
                    notify('Saved keys locally in browser');
                  }}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold transition cursor-pointer"
                >
                  <Check className="w-3.5 h-3.5" />
                  Save in Browser
                </button>
                <button
                  type="button"
                  onClick={() => {
                    localStorage.removeItem('video_agent_gemini_key');
                    localStorage.removeItem('video_agent_elevenlabs_key');
                    localStorage.removeItem('video_agent_gemini_env');
                    setLocalGeminiKey('');
                    setLocalElevenLabsKey('');
                    setHasSavedEnv(false);
                    notify('Cleared local config');
                  }}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-white/5 hover:bg-white/10 text-slate-300 text-xs font-medium border border-white/10 transition cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  Clear
                </button>
              </div>
            </div>
          </div>
        )}
      </main>

      {/* Toast */}
      {toast && (
        <div className="fixed bottom-5 right-5 px-4 py-2.5 rounded-xl bg-[#13192b]/95 backdrop-blur-xl border border-indigo-400/30 text-sm text-white shadow-2xl z-50">
          {toast}
        </div>
      )}
    </div>
  );
}
