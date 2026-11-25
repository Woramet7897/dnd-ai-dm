export interface CurrencyDTO {
  gp: number;
  sp: number;
  cp: number;
  text: string;
}

export interface SaveSummaryDTO {
  name: string;
  level: number;
  race_name: string;
  race_th: string;
  class_name: string;
  class_th: string;
  subclass_name: string;
  summary_line: string;
  location_name: string;
  day: number;
  period_th: string;
  hp_current: number;
  hp_max: number;
  ac: number;
  currency: CurrencyDTO;
  saved_at_epoch: number;
  saved_at_label: string;
  has_pending_narration: boolean;
  pending_narration_status: string | null;
}

export interface SavesListResponse {
  saves: SaveSummaryDTO[];
  total: number;
}

export interface ShellPlayerDTO {
  name: string;
  level: number;
  race_name: string;
  race_th: string;
  class_name: string;
  class_th: string;
  subclass_name: string;
  background_name: string;
  hp_current: number;
  hp_max: number;
  hp_temp: number;
  ac: number;
  xp_current: number;
  xp_next: number | null;
  currency: CurrencyDTO;
  has_spells: boolean;
}

export interface ShellContextFlagsDTO {
  has_spells: boolean;
  can_access_town_services: boolean;
  has_shops: boolean;
  has_notice_board: boolean;
  is_combat_active: boolean;
  combat_lock_reason: string | null;
  has_pending_narration: boolean;
  pending_narration_status: string | null;
}

export interface GameSessionDTO {
  active: boolean;
  character_name: string | null;
  player: ShellPlayerDTO | null;
  location_name: string;
  room_description: string;
  day: number;
  period_th: string;
  context_flags: ShellContextFlagsDTO;
}

export interface EngineStatusDTO {
  configured_engine: string;
  active_engine: string;
  active_model: string;
  api_key_configured: boolean;
  ollama_reachable: boolean | null;
  ollama_models: string[];
  ready: boolean;
  status_label: string;
  dev_shell_preview_enabled: boolean;
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errBody = await res.json();
      if (errBody && typeof errBody.detail === 'string') {
        detail = errBody.detail;
      }
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const apiClient = {
  listSaves: () => requestJson<SavesListResponse>('/api/saves'),
  loadSave: (name: string) =>
    requestJson<GameSessionDTO>(`/api/saves/${encodeURIComponent(name)}/load`, { method: 'POST' }),
  deleteSave: (name: string) =>
    requestJson<{ deleted: boolean; name: string }>(`/api/saves/${encodeURIComponent(name)}`, {
      method: 'DELETE',
    }),
  saveCurrent: () =>
    requestJson<{ saved: boolean; character_name: string }>('/api/saves/save-current', {
      method: 'POST',
    }),
  getSession: () => requestJson<GameSessionDTO>('/api/session'),
  closeSession: () => requestJson<GameSessionDTO>('/api/session/close', { method: 'POST' }),
  getEngineStatus: () => requestJson<EngineStatusDTO>('/api/engine/status'),
  resetRecommendedEngine: () =>
    requestJson<EngineStatusDTO>('/api/engine/reset-recommended', { method: 'POST' }),
};
