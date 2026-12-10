import type {
  AppSettingsResponse,
  CatalogueColumnMapping,
  FarmerColumnMapping,
  LedgerRunEntry,
  OverviewResponse,
  SyncSessionState,
} from '../types/sync';

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = body.detail;
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getHealth: () =>
    request<{
      status: string;
      ai_provider: string;
      ai_configured: boolean;
      active_model: string | null;
      cached_models_count: number;
    }>('/api/health'),

  getOverview: () => request<OverviewResponse>('/api/overview'),

  getHistory: () => request<{ runs: LedgerRunEntry[] }>('/api/history'),

  getSettings: () => request<AppSettingsResponse>('/api/settings'),

  updateSettings: (payload: {
    auto_match_threshold: number;
    review_threshold: number;
    ai_auto_approve_threshold: number;
    stock_unit_convention: 'pack_count' | 'base_unit';
  }) =>
    request<AppSettingsResponse>('/api/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  saveApiKey: (apiKey: string) =>
    request<AppSettingsResponse>('/api/settings/api-key', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ api_key: apiKey }),
    }),

  clearApiKey: () =>
    request<AppSettingsResponse>('/api/settings/api-key', {
      method: 'DELETE',
    }),

  refreshModels: () =>
    request<AppSettingsResponse>('/api/settings/models/refresh', {
      method: 'POST',
    }),

  uploadWorkbooks: (catalogueFile: File, farmerFile: File) => {
    const formData = new FormData();
    formData.append('catalogue', catalogueFile);
    formData.append('farmer', farmerFile);
    return request<SyncSessionState>('/api/sessions/upload', {
      method: 'POST',
      body: formData,
    });
  },

  runMatching: (
    sessionId: string,
    payload: {
      use_ai: boolean;
      auto_threshold?: number;
      review_threshold?: number;
      stock_unit_convention?: 'pack_count' | 'base_unit';
      catalogue_mapping?: CatalogueColumnMapping;
      farmer_mapping?: FarmerColumnMapping;
    },
  ) =>
    request<SyncSessionState>(`/api/sessions/${sessionId}/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  submitReview: (
    sessionId: string,
    payload: {
      farmer_excel_row: number;
      action: 'approve' | 'reject' | 'select_candidate' | 'mark_unmatched';
      selected_item_code?: string;
      note?: string;
    },
  ) =>
    request<SyncSessionState>(`/api/sessions/${sessionId}/review`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  commitUpdates: (sessionId: string, force = false) =>
    request<SyncSessionState>(`/api/sessions/${sessionId}/commit`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ force }),
    }),

  getDownloadUrl: (
    sessionId: string,
    artifact: 'updated_catalogue' | 'reconciliation_report' | 'manual_review_csv' | 'unmatched_csv',
  ) => `/api/sessions/${sessionId}/download/${artifact}`,
};
