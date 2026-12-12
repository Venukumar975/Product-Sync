import { useEffect, useState } from 'react';
import {
  Activity,
  CheckCircle2,
  KeyRound,
  RefreshCw,
  Save,
  Sliders,
  Trash2,
} from 'lucide-react';
import { api } from '../services/api';
import type { AppSettingsResponse, RulesConfigResponse } from '../types/sync';

interface SettingsPageProps {
  onAiStatusChange?: () => void;
}

type SettingsTab = 'api' | 'thresholds';

export function SettingsPage({ onAiStatusChange }: SettingsPageProps) {
  const [activeTab, setActiveTab] = useState<SettingsTab>('api');
  const [settings, setSettings] = useState<AppSettingsResponse | null>(null);
  const [rules, setRules] = useState<RulesConfigResponse | null>(null);
  const [apiKeyInput, setApiKeyInput] = useState('');
  const [saving, setSaving] = useState(false);
  const [verifyingKey, setVerifyingKey] = useState(false);
  const [refreshingModels, setRefreshingModels] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api.getSettings(), api.getRules()])
      .then(([s, r]) => {
        setSettings(s);
        setRules(r);
      })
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
        size_tolerance_ratio: settings.size_tolerance_ratio,
        ambiguity_margin: settings.ambiguity_margin,
        noise_min_frequency: settings.noise_min_frequency,
        ai_batch_size: settings.ai_batch_size,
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
      setSavedMsg(`Refreshed model cache: ${updated.cached_models.length} live model(s) verified.`);
      onAiStatusChange?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to refresh models.');
    } finally {
      setRefreshingModels(false);
    }
  };

  if (!settings || !rules) {
    return <div className="p-6 text-sm text-slate-600">Loading settings...</div>;
  }

  return (
    <div className="space-y-4 w-full max-w-6xl">
      {/* Section Switcher Tabs */}
      <div
        role="tablist"
        aria-label="Settings sections"
        className="inline-flex p-1.5 bg-white border border-slate-300 rounded-xl gap-1.5 shadow-2xs"
      >
        {[
          { id: 'api' as const, label: 'API & Model Engine', icon: KeyRound },
          { id: 'thresholds' as const, label: 'Matching Thresholds', icon: Sliders },
        ].map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => {
                setActiveTab(tab.id);
                setSavedMsg(null);
                setError(null);
              }}
              className={`inline-flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold transition-colors ${
                active
                  ? 'bg-[#1B4332] text-white shadow-2xs'
                  : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-red-50 border border-red-300 text-sm text-red-800">
          {error}
        </div>
      )}
      {savedMsg && (
        <div className="p-3.5 rounded-xl bg-emerald-50 border border-emerald-300 text-sm text-emerald-900 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-emerald-700 shrink-0" />
          <span>{savedMsg}</span>
        </div>
      )}

      {/* TAB 1: API & Model Engine */}
      {activeTab === 'api' && (
        <div className="space-y-5">
          <div className="bg-white border border-slate-300 rounded-xl shadow-xs overflow-hidden">
            <div className="px-6 py-4 bg-emerald-50/70 border-b border-emerald-200 flex items-start justify-between gap-4">
              <div>
                <h2 className="text-base font-semibold text-emerald-950 flex items-center gap-2">
                  <KeyRound className="w-4 h-4 text-emerald-700" />
                  <span>Gemini API Key &amp; Self-Healing Model Engine</span>
                </h2>
                <p className="mt-0.5 text-xs text-emerald-800/80">
                  Keys are verified against Google AI and stored on the backend. Live models are
                  cached for 7 days with automatic 404/429 failover.
                </p>
              </div>
              <span
                className={`px-2.5 py-1 rounded-full text-xs font-semibold border shrink-0 ${
                  settings.ai_configured
                    ? 'bg-white text-emerald-800 border-emerald-300'
                    : 'bg-slate-100 text-slate-600 border-slate-300'
                }`}
              >
                {settings.ai_configured ? `Key: ${settings.masked_api_key || 'Configured'}` : 'No Key Set'}
              </span>
            </div>

            <div className="p-6 space-y-5">
              <div className="flex flex-col sm:flex-row gap-2.5">
                <input
                  type="password"
                  value={apiKeyInput}
                  onChange={(e) => setApiKeyInput(e.target.value)}
                  placeholder="Paste new Gemini API key to verify & save..."
                  aria-label="Gemini API Key"
                  className="flex-1 px-3 py-2 bg-slate-50 border border-slate-300 rounded-lg text-sm focus:bg-white focus:outline-none focus:ring-2 focus:ring-[#1B4332]"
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
                    className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium text-red-700 bg-red-50 border border-red-300 hover:bg-red-100 disabled:opacity-40"
                  >
                    <Trash2 className="w-4 h-4" />
                    <span>Clear</span>
                  </button>
                )}
              </div>

              <div className="p-4 rounded-xl bg-slate-50 border border-slate-300 space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                      Active (First-Priority) Model
                    </p>
                    <p className="mt-0.5 text-sm font-mono font-bold text-slate-900">
                      {settings.active_model ?? 'Not discovered yet'}
                    </p>
                    {settings.cache_expires_at && (
                      <p className="text-[11px] text-slate-500">
                        7-day TTL cache expires: {new Date(settings.cache_expires_at).toLocaleString()}
                      </p>
                    )}
                  </div>

                  <button
                    type="button"
                    disabled={!settings.ai_configured || refreshingModels}
                    onClick={handleRefreshModels}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold bg-[#E9F5EE] text-[#1B4332] border border-emerald-300 hover:bg-[#D8F3DC] disabled:opacity-40"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${refreshingModels ? 'animate-spin' : ''}`} />
                    <span>{refreshingModels ? 'Refreshing Models...' : 'Refresh Models'}</span>
                  </button>
                </div>

                {settings.cached_models.length > 0 && (
                  <div>
                    <p className="text-xs text-slate-600 font-medium mb-1.5">
                      Validated Failover Queue ({settings.cached_models.length}):
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {settings.cached_models.map((m, idx) => (
                        <span
                          key={m}
                          className={`px-2.5 py-1 rounded-md text-xs font-mono border ${
                            idx === 0
                              ? 'bg-[#E9F5EE] text-[#1B4332] border-emerald-300 font-semibold'
                              : 'bg-white text-slate-700 border-slate-300'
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
          </div>

          <div className="bg-white border border-slate-300 rounded-xl p-5 shadow-xs">
            <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
              <Activity className="w-4 h-4 text-[#1B4332]" />
              <span>Cumulative AI API Calls (Across All Sessions)</span>
            </h3>
            <div className="mt-3 grid grid-cols-2 sm:grid-cols-4 gap-3">
              {[
                { label: 'Noise & Symbols', val: rules.cumulative_api_calls.noise_rules ?? 0, cls: 'bg-emerald-50 border-emerald-200 text-emerald-900' },
                { label: 'Category Groups', val: rules.cumulative_api_calls.category_groups ?? 0, cls: 'bg-blue-50 border-blue-200 text-blue-900' },
                { label: 'Product Aliases', val: rules.cumulative_api_calls.product_aliases ?? 0, cls: 'bg-amber-50 border-amber-200 text-amber-900' },
                { label: 'Product Matching', val: rules.cumulative_api_calls.product_matching ?? 0, cls: 'bg-slate-100 border-slate-300 text-slate-900' },
              ].map((stat) => (
                <div key={stat.label} className={`p-3 rounded-lg border ${stat.cls}`}>
                  <p className="text-[11px] font-medium opacity-80">{stat.label}</p>
                  <p className="mt-1 text-xl font-bold tabular-nums">{stat.val}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: Matching Thresholds */}
      {activeTab === 'thresholds' && (
        <div className="bg-white border border-slate-300 rounded-xl shadow-xs overflow-hidden">
          <div className="px-6 py-4 bg-slate-100 border-b border-slate-300 flex items-start justify-between gap-4">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Matching Thresholds &amp; Stock Rules
              </h2>
              <p className="mt-0.5 text-xs text-slate-600">
                Tune how strict or flexible name matching, pack-size tolerance, and ambiguity detection should be.
              </p>
            </div>
            <button
              type="button"
              onClick={() =>
                setSettings({
                  ...settings,
                  auto_match_threshold: 0.88,
                  review_threshold: 0.65,
                  ai_auto_approve_threshold: 0.90,
                  size_tolerance_ratio: 0.10,
                  ambiguity_margin: 0.03,
                  noise_min_frequency: 3,
                  ai_batch_size: 5,
                  stock_unit_convention: 'pack_count',
                })
              }
              className="text-xs font-semibold text-[#1B4332] hover:underline shrink-0"
            >
              Reset to Defaults
            </button>
          </div>

          <div className="p-6 space-y-6">
            {/* Group 1: Name Matching */}
            <div className="space-y-3">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                1. Name Matching Thresholds
              </h3>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <label className="block text-sm p-3.5 rounded-xl bg-slate-50 border border-slate-300">
                  <span className="font-semibold text-slate-800">Auto-Match Threshold</span>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    max="1"
                    value={settings.auto_match_threshold}
                    onChange={(e) =>
                      setSettings({ ...settings, auto_match_threshold: Number(e.target.value) })
                    }
                    className="mt-1.5 w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-sm"
                  />
                  <span className="mt-1.5 block text-[11px] text-slate-600">
                    Default 0.88. Scores at or above this auto-match (if safety gates pass).
                  </span>
                </label>

                <label className="block text-sm p-3.5 rounded-xl bg-slate-50 border border-slate-300">
                  <span className="font-semibold text-slate-800">Manual Review Threshold</span>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    max="1"
                    value={settings.review_threshold}
                    onChange={(e) =>
                      setSettings({ ...settings, review_threshold: Number(e.target.value) })
                    }
                    className="mt-1.5 w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-sm"
                  />
                  <span className="mt-1.5 block text-[11px] text-slate-600">
                    Default 0.65. Scores below this are ignored; 0.65–Auto go to Manual Review.
                  </span>
                </label>

                <label className="block text-sm p-3.5 rounded-xl bg-slate-50 border border-slate-300">
                  <span className="font-semibold text-slate-800">Ambiguity Tie Margin</span>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    max="0.25"
                    value={settings.ambiguity_margin}
                    onChange={(e) =>
                      setSettings({ ...settings, ambiguity_margin: Number(e.target.value) })
                    }
                    className="mt-1.5 w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-sm"
                  />
                  <span className="mt-1.5 block text-[11px] text-slate-600">
                    Default 0.03. If 2+ candidates score within this margin, route to Manual Review.
                  </span>
                </label>
              </div>
            </div>

            {/* Group 2: Variant & Stock Rules */}
            <div className="space-y-3">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                2. Variant &amp; Stock Rules
              </h3>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <label className="block text-sm p-3.5 rounded-xl bg-slate-50 border border-slate-300">
                  <span className="font-semibold text-slate-800">Pack Size Tolerance Ratio</span>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    max="0.5"
                    value={settings.size_tolerance_ratio}
                    onChange={(e) =>
                      setSettings({ ...settings, size_tolerance_ratio: Number(e.target.value) })
                    }
                    className="mt-1.5 w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-sm"
                  />
                  <span className="mt-1.5 block text-[11px] text-slate-600">
                    Default 0.10 (±10%). Set to 0 for strict exact pack-size equality.
                  </span>
                </label>

                <label className="block text-sm p-3.5 rounded-xl bg-slate-50 border border-slate-300">
                  <span className="font-semibold text-slate-800">Stock Unit Convention</span>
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
                  <span className="mt-1.5 block text-[11px] text-slate-600">
                    Determines whether stock increments by pack count or delivered weight/units.
                  </span>
                </label>
              </div>
            </div>

            {/* Group 3: AI & Pre-Flight Thresholds */}
            <div className="space-y-3">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                3. AI &amp; Pre-Flight Thresholds
              </h3>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <label className="block text-sm p-3.5 rounded-xl bg-slate-50 border border-slate-300">
                  <span className="font-semibold text-slate-800">AI Auto-Approve Confidence</span>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    max="1"
                    value={settings.ai_auto_approve_threshold}
                    onChange={(e) =>
                      setSettings({ ...settings, ai_auto_approve_threshold: Number(e.target.value) })
                    }
                    className="mt-1.5 w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-sm"
                  />
                  <span className="mt-1.5 block text-[11px] text-slate-600">
                    Default 0.90. AI suggestions below this always route to Manual Review.
                  </span>
                </label>

                <label className="block text-sm p-3.5 rounded-xl bg-slate-50 border border-slate-300">
                  <span className="font-semibold text-slate-800">AI Batch Size (3–10)</span>
                  <input
                    type="number"
                    step="1"
                    min="3"
                    max="10"
                    value={settings.ai_batch_size}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        ai_batch_size: Math.max(3, Math.min(10, Number(e.target.value) || 5)),
                      })
                    }
                    className="mt-1.5 w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-sm"
                  />
                  <span className="mt-1.5 block text-[11px] text-slate-600">
                    Default 5. Sends ~{Math.floor(600 / Math.max(3, Math.min(10, settings.ai_batch_size || 5)))} candidates/row (~30k token cap).
                  </span>
                </label>

                <label className="block text-sm p-3.5 rounded-xl bg-slate-50 border border-slate-300">
                  <span className="font-semibold text-slate-800">Noise Word Min Frequency</span>
                  <input
                    type="number"
                    step="1"
                    min="1"
                    max="50"
                    value={settings.noise_min_frequency}
                    onChange={(e) =>
                      setSettings({ ...settings, noise_min_frequency: Math.max(1, Number(e.target.value)) })
                    }
                    className="mt-1.5 w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-sm"
                  />
                  <span className="mt-1.5 block text-[11px] text-slate-600">
                    Default 3. Words must appear in at least this many products for Pre-Flight AI.
                  </span>
                </label>
              </div>
            </div>

            <div className="flex justify-end pt-1">
              <button
                type="button"
                disabled={saving}
                onClick={handleSaveThresholds}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg text-sm font-semibold text-white bg-[#1B4332] hover:opacity-95 disabled:opacity-50"
              >
                <Save className="w-4 h-4" />
                <span>{saving ? 'Saving...' : 'Save Thresholds'}</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
