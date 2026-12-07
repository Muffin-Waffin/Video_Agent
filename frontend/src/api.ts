export type RunStatus = 'running' | 'waiting_hitl' | 'completed' | 'error';

export interface AuthUser {
  id: string;
  email: string;
  name?: string | null;
  picture?: string | null;
}

export interface AuthConfig {
  google_configured: boolean;
  google_client_id?: string | null;
}

export interface ApprovedShot {
  shot_index: number;
  beat_name: string;
  comp_id: string;
  tsx_path?: string;
  mp4_path?: string;
  still_path?: string;
  mp4_url?: string | null;
  still_url?: string | null;
  total_frames?: number;
}

export interface RunResult {
  story_id?: string | null;
  run_dir?: string | null;
  title?: string | null;
  audio_path?: string | null;
  audio_url?: string | null;
  audio_duration?: string | null;
  words_json_path?: string | null;
  characters_tsx_path?: string | null;
  current_shot_idx?: number | null;
  total_planned_shots?: number | null;
  approved_shots?: ApprovedShot[];
  full_comp_id?: string | null;
  final_mp4_path?: string | null;
  final_mp4_url?: string | null;
}

export interface InterruptInfo {
  shot_index: number;
  total_shots: number;
  beat_name: string;
  narration: string;
  comp_id: string;
  still_path?: string;
  mp4_path?: string;
  still_url?: string | null;
  mp4_url?: string | null;
}

export interface RunRecord {
  thread_id: string;
  user_id: string;
  topic: string;
  status: RunStatus;
  story_id?: string | null;
  interrupt?: InterruptInfo | null;
  result?: RunResult;
  artifacts?: Record<string, string>;
  error?: string | null;
  created_at: string;
  updated_at: string;
}

export interface StoryItem {
  story_id: string;
  thread_id: string;
  topic: string;
  status: RunStatus;
  final_mp4_url?: string | null;
  shots: { name: string; mp4_url?: string | null; still_url?: string | null }[];
  has_script: boolean;
  has_audio: boolean;
}

export interface StartRunPayload {
  topic: string;
  max_shots?: number | null;
  skip_audio: boolean;
  skip_render: boolean;
  auto_approve: boolean;
}

const TOKEN_KEY = 'video_agent_token';
export const API_BASE = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '');

export function getBearerToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setBearerToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearBearerToken(): void {
  localStorage.removeItem(TOKEN_KEY);
}

function extractKeyFromValue(raw: string, varName: string): string | null {
  const trimmedAll = raw.trim();
  if (!trimmedAll) return null;
  const regex = new RegExp(`^(?:export\\s+)?${varName}\\s*=\\s*(.+)$`);
  for (const line of trimmedAll.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith('#')) continue;
    const match = trimmed.match(regex);
    if (match) {
      return match[1].trim().replace(/^["']|["']$/g, '');
    }
  }
  if (!trimmedAll.includes('=')) {
    return trimmedAll.replace(/^["']|["']$/g, '');
  }
  return null;
}

export function getLocalGeminiKey(): string | null {
  const direct = localStorage.getItem('video_agent_gemini_key');
  if (direct) {
    const parsed = extractKeyFromValue(direct, 'GEMINI_API_KEY');
    if (parsed) return parsed;
  }
  const legacy = localStorage.getItem('video_agent_gemini_env');
  return legacy ? extractKeyFromValue(legacy, 'GEMINI_API_KEY') : null;
}

export function getLocalElevenLabsKey(): string | null {
  const direct = localStorage.getItem('video_agent_elevenlabs_key');
  if (direct) {
    const parsed = extractKeyFromValue(direct, 'ELEVENLABS_API_KEY');
    if (parsed) return parsed;
  }
  const legacy = localStorage.getItem('video_agent_gemini_env');
  return legacy ? extractKeyFromValue(legacy, 'ELEVENLABS_API_KEY') : null;
}

function byokHeaders(): Record<string, string> {
  const headers: Record<string, string> = {};
  const gemini = getLocalGeminiKey();
  const eleven = getLocalElevenLabsKey();
  if (gemini) headers['X-Gemini-Api-Key'] = gemini;
  if (eleven) headers['X-ElevenLabs-Api-Key'] = eleven;
  return headers;
}

export function mediaUrl(relUrl?: string | null): string | null {
  if (!relUrl) return null;
  if (relUrl.startsWith('http://') || relUrl.startsWith('https://')) {
    return relUrl;
  }
  const fullUrl = `${API_BASE}${relUrl}`;
  const token = getBearerToken();
  if (!token) return fullUrl;
  const sep = fullUrl.includes('?') ? '&' : '?';
  return `${fullUrl}${sep}token=${encodeURIComponent(token)}`;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getBearerToken();
  const headers: Record<string, string> = {
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...(init.body ? { 'Content-Type': 'application/json' } : {}),
    ...((init.headers as Record<string, string>) || {}),
  };
  const resp = await fetch(`${API_BASE}${path}`, { ...init, headers });
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    if (resp.status === 401) {
      clearBearerToken();
    }
    throw new Error(data.detail || `Request failed (${resp.status})`);
  }
  return data as T;
}

export const api = {
  health: () => request<{ status: string }>('/api/health'),
  authConfig: () => request<AuthConfig>('/api/auth/config'),
  guestLogin: () =>
    request<{ access_token: string; token_type: string; user: AuthUser }>('/api/auth/guest', {
      method: 'POST',
    }),
  me: () => request<AuthUser>('/api/auth/me'),
  logout: () => request<{ status: string }>('/api/auth/logout', { method: 'POST' }),
  listRuns: () => request<RunRecord[]>('/api/runs'),
  getRun: (threadId: string) => request<RunRecord>(`/api/runs/${threadId}`),
  startRun: (payload: StartRunPayload) => {
    return request<{ thread_id: string; status: RunStatus }>('/api/runs', {
      method: 'POST',
      headers: byokHeaders(),
      body: JSON.stringify(payload),
    });
  },
  submitHitl: (threadId: string, decision: 'approve' | 'revise' | 'finish', feedback?: string) => {
    return request<{ thread_id: string; status: RunStatus }>(`/api/runs/${threadId}/hitl`, {
      method: 'POST',
      headers: byokHeaders(),
      body: JSON.stringify({ decision, feedback: feedback || null }),
    });
  },
  renameRun: (threadId: string, topic: string) =>
    request<{ status: string; thread_id: string; topic: string }>(`/api/runs/${threadId}`, {
      method: 'PATCH',
      body: JSON.stringify({ topic }),
    }),
  deleteRun: (threadId: string) =>
    request<{ status: string }>(`/api/runs/${threadId}`, { method: 'DELETE' }),
  listStories: () => request<StoryItem[]>('/api/stories'),
  launchRemotion: () => request<{ url: string; status: string }>('/api/remotion-studio', { method: 'POST' }),
};
