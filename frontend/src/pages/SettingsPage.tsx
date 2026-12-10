import { useEffect, useState } from 'react';
import { CheckCircle2, KeyRound, RefreshCw, Save, Trash2 } from 'lucide-react';
import { api } from '../services/api';
import type { AppSettingsResponse } from '../types/sync';

interface SettingsPageProps {
  onAiStatusChange?: () => void;
}

export function SettingsPage({ onAiStatusChange }: SettingsPageProps) {
  const [settings, setSettings] = useState<AppSettingsResponse | null>(null);
  const [apiKeyInput, setApiKeyInput] = useState('');
  const [saving, setSaving] = useState(false);
  const [verifyingKey, setVerifyingKey] = useState(false);
  const [refreshingModels, setRefreshingModels] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getSettings()
      .then(setSettings)
      .catch((err) => setError(err instanceof Error ? err.message : 'Failed to load settings.'));
  }, []);

  const handleSaveThresholds = async () => {
    if (!settings) return;
    setSaving(true);
    setSavedMsg(null);
    setError(null);
    try {
      const updated = await api.updateSettings({
        auto_match_threshold: settings.auto_match_threshold,
        review_threshold: settings.review_threshold,
        ai_auto_approve_threshold: settings.ai_auto_approve_threshold,
        stock_unit_convention: settings.stock_unit_convention,
      });
      setSettings(updated);
      setSavedMsg('Matching thresholds and stock convention saved.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save settings.');
    } finally {
      setSaving(false);
    }
  };

  const handleVerifyAndSaveKey = async () => {
    if (!apiKeyInput.trim()) return;
    setVerifyingKey(true);
    setSavedMsg(null);
    setError(null);
    try {
      const updated = await api.saveApiKey(apiKeyInput.trim());
      setSettings(updated);
      setApiKeyInput('');
      setSavedMsg(
        `API key verified! Discovered ${updated.cached_models.length} live model(s); active model: ${updated.active_model ?? 'none'}.`,
      );
      onAiStatusChange?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'API key verification failed.');
    } finally {
      setVerifyingKey(false);
    }
  };

  const handleClearKey = async () => {
    setVerifyingKey(true);
    setSavedMsg(null);
    setError(null);
    try {
      const updated = await api.clearApiKey();
      setSettings(updated);
      setSavedMsg('API key and cached models cleared.');
      onAiStatusChange?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to clear API key.');
    } finally {
      setVerifyingKey(false);
    }
  };

  const handleRefreshModels = async () => {
    setRefreshingModels(true);
    setSavedMsg(null);
    setError(null);
    try {
      const updated = await api.refreshModels();
      setSettings(updated);
      setSavedMsg(
        `Refreshed model cache: ${updated.cached_models.length} live model(s) verified.`,
      );
      onAiStatusChange?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to refresh models.');
    } finally {
      setRefreshingModels(false);
    }
  };

  if (!settings) {
    return <div className="p-6 text-sm text-slate-500">Loading settings...</div>;
  }

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900 tracking-tight">Settings</h1>
        <p className="mt-1 text-sm text-slate-600">
          Configure Gemini API credentials, self-healing model cache, and matching thresholds.
        </p>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-50 border border-red-200 text-sm text-red-800">
          {error}
        </div>
      )}
      {savedMsg && (
        <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 text-sm text-emerald-800 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{savedMsg}</span>
        </div>
      )}

      {/* AI Provider & Model Cache Engine */}
      <div className="bg-white border border-slate-200 rounded-xl p-6 space-y-5">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900 flex items-center gap-2">
              <KeyRound className="w-4 h-4 text-[#1B4332]" />
              <span>Gemini API Key & Self-Healing Model Engine</span>
            </h2>
            <p className="mt-1 text-xs text-slate-500">
              Keys are verified against Google AI and stored securely on the backend. Live models are
              cached for 7 days with automatic 404/429 failover.
            </p>
          </div>
          <span
            className={`px-2.5 py-1 rounded-full text-xs font-medium border ${
              settings.ai_configured
                ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                : 'bg-slate-100 text-slate-600 border-slate-200'
            }`}
          >
            {settings.ai_configured ? `Key: ${settings.masked_api_key || 'Configured'}` : 'No Key Set'}
          </span>
        </div>

        <div className="flex flex-col sm:flex-row gap-2.5">
          <input
            type="password"
            value={apiKeyInput}
            onChange={(e) => setApiKeyInput(e.target.value)}
            placeholder="Paste new Gemini API key to verify & save..."
            aria-label="Gemini API Key"
            className="flex-1 px-3 py-2 border border-slate-300 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-[#1B4332]"
          />
          <button
            type="button"
            disabled={!apiKeyInput.trim() || verifyingKey}
            onClick={handleVerifyAndSaveKey}
            className="px-4 py-2 rounded-lg text-sm font-medium text-white bg-[#1B4332] hover:opacity-95 disabled:opacity-40"
          >
            {verifyingKey ? 'Verifying...' : 'Verify & Save Key'}
          </button>
          {settings.ai_configured && (
            <button
              type="button"
              disabled={verifyingKey}
              onClick={handleClearKey}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium text-red-700 bg-red-50 border border-red-200 hover:bg-red-100 disabled:opacity-40"
            >
              <Trash2 className="w-4 h-4" />
              <span>Clear</span>
            </button>
          )}
        </div>

        <div className="pt-4 border-t border-slate-200 space-y-3">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Active (First-Priority) Model
              </p>
              <p className="mt-0.5 text-sm font-mono font-semibold text-slate-900">
                {settings.active_model ?? 'Not discovered yet'}
              </p>
              {settings.cache_expires_at && (
                <p className="text-[11px] text-slate-400">
                  7-day TTL cache expires: {new Date(settings.cache_expires_at).toLocaleString()}
                </p>
              )}
            </div>

            <button
              type="button"
              disabled={!settings.ai_configured || refreshingModels}
              onClick={handleRefreshModels}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-medium bg-[#E9F5EE] text-[#1B4332] hover:bg-[#D8F3DC] disabled:opacity-40"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshingModels ? 'animate-spin' : ''}`} />
              <span>{refreshingModels ? 'Refreshing Models...' : 'Refresh Models'}</span>
            </button>
          </div>

          {settings.cached_models.length > 0 && (
            <div>
              <p className="text-xs text-slate-500 mb-1.5">
                Validated Failover Queue ({settings.cached_models.length}):
              </p>
              <div className="flex flex-wrap gap-1.5">
                {settings.cached_models.map((m, idx) => (
                  <span
                    key={m}
                    className={`px-2.5 py-1 rounded-md text-xs font-mono border ${
                      idx === 0
                        ? 'bg-[#E9F5EE] text-[#1B4332] border-emerald-300 font-semibold'
                        : 'bg-slate-50 text-slate-600 border-slate-200'
                    }`}
                  >
                    {idx + 1}. {m}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Matching & Stock Thresholds */}
      <div className="bg-white border border-slate-200 rounded-xl p-6 space-y-5">
        <h2 className="text-base font-semibold text-slate-900">Matching & Stock Rules</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <label className="block text-sm">
            <span className="font-medium text-slate-700">Auto-Match Threshold</span>
            <input
              type="number"
              step="0.01"
              min="0"
              max="1"
              value={settings.auto_match_threshold}
              onChange={(e) =>
                setSettings({ ...settings, auto_match_threshold: Number(e.target.value) })
              }
              className="mt-1.5 w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
            />
          </label>

          <label className="block text-sm">
            <span className="font-medium text-slate-700">Manual Review Threshold</span>
            <input
              type="number"
              step="0.01"
              min="0"
              max="1"
              value={settings.review_threshold}
              onChange={(e) =>
                setSettings({ ...settings, review_threshold: Number(e.target.value) })
              }
              className="mt-1.5 w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
            />
          </label>
        </div>

        <label className="block text-sm">
          <span className="font-medium text-slate-700">Stock Unit Convention</span>
          <select
            value={settings.stock_unit_convention}
            onChange={(e) =>
              setSettings({
                ...settings,
                stock_unit_convention: e.target.value as 'pack_count' | 'base_unit',
              })
            }
            className="mt-1.5 w-full px-3 py-2 border border-slate-300 rounded-lg text-sm bg-white"
          >
            <option value="pack_count">Pack Count (Count of Pack — recommended)</option>
            <option value="base_unit">Base Unit (Delivered Quantity)</option>
          </select>
        </label>

        <div className="flex justify-end">
          <button
            type="button"
            disabled={saving}
            onClick={handleSaveThresholds}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-white bg-[#1B4332] hover:opacity-95 disabled:opacity-50"
          >
            <Save className="w-4 h-4" />
            <span>{saving ? 'Saving...' : 'Save Thresholds'}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
