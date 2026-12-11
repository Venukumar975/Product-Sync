import { useEffect, useState } from 'react';
import {
  BookOpen,
  CheckCircle2,
  FolderTree,
  Plus,
  Sparkles,
  Tag,
  Trash2,
  X,
} from 'lucide-react';
import { api } from '../services/api';
import type { RulesConfigResponse } from '../types/sync';

interface RulesPageProps {
  sessionApiCalls?: Record<string, number> | null;
}

type RulesTab = 'noise' | 'categories' | 'aliases';

export function RulesPage({ sessionApiCalls }: RulesPageProps) {
  const [activeTab, setActiveTab] = useState<RulesTab>('noise');
  const [rules, setRules] = useState<RulesConfigResponse | null>(null);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [newNoiseWord, setNewNoiseWord] = useState('');
  const [newSymbol, setNewSymbol] = useState('');
  const [newCatInput, setNewCatInput] = useState<Record<string, string>>({});
  const [newAliasCanon, setNewAliasCanon] = useState('');
  const [newAliasSyn, setNewAliasSyn] = useState('');
  const [confirmClear, setConfirmClear] = useState<'tab' | 'all' | null>(null);
  const [clearing, setClearing] = useState(false);

  useEffect(() => {
    api
      .getRules()
      .then(setRules)
      .catch((err) => setError(err instanceof Error ? err.message : 'Failed to load JSON rules.'));
  }, []);

  const handleSaveRules = async (nextRules: RulesConfigResponse) => {
    setSavedMsg(null);
    setError(null);
    try {
      const updated = await api.updateRules({
        noise_words: nextRules.noise_words,
        strip_symbols: nextRules.strip_symbols,
        compatible_category_groups: nextRules.compatible_category_groups,
        product_aliases: nextRules.product_aliases,
      });
      setRules(updated);
      setSavedMsg('Saved to config/aliases.json');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save rules.');
    }
  };

  const handleClearConfirmed = async () => {
    if (!rules || !confirmClear) return;
    setClearing(true);
    try {
      if (confirmClear === 'all') {
        await handleSaveRules({
          ...rules,
          noise_words: [],
          strip_symbols: [],
          compatible_category_groups: {},
          product_aliases: {},
        });
        setSavedMsg('Cleared all 3 JSON rule sets in config/aliases.json');
      } else if (activeTab === 'noise') {
        await handleSaveRules({ ...rules, noise_words: [], strip_symbols: [] });
        setSavedMsg('Cleared Noise Words & Strip Symbols in config/aliases.json');
      } else if (activeTab === 'categories') {
        await handleSaveRules({ ...rules, compatible_category_groups: {} });
        setSavedMsg('Cleared Category Groups in config/aliases.json');
      } else {
        await handleSaveRules({ ...rules, product_aliases: {} });
        setSavedMsg('Cleared Product Aliases in config/aliases.json');
      }
      setConfirmClear(null);
    } finally {
      setClearing(false);
    }
  };

  if (!rules) {
    return <div className="p-6 text-sm text-slate-600">Loading JSON rules...</div>;
  }

  return (
    <div className="space-y-5 w-full max-w-6xl">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900 tracking-tight">
            Rules &amp; JSONs
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Inspect and edit the 3 exposed rule sets stored in{' '}
            <code className="px-1.5 py-0.5 rounded bg-slate-200/80 text-xs font-mono text-slate-800">
              config/aliases.json
            </code>
            .
          </p>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => setConfirmClear('tab')}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium border border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
          >
            <Trash2 className="w-3.5 h-3.5 text-slate-500" />
            <span>
              Clear{' '}
              {activeTab === 'noise'
                ? 'Noise & Symbols'
                : activeTab === 'categories'
                  ? 'Categories'
                  : 'Aliases'}
            </span>
          </button>
          <button
            type="button"
            onClick={() => setConfirmClear('all')}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium border border-amber-300 bg-amber-50 text-amber-900 hover:bg-amber-100"
          >
            <Trash2 className="w-3.5 h-3.5 text-amber-700" />
            <span>Clear All JSONs</span>
          </button>
        </div>
      </div>

      {confirmClear && (
        <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-300 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <p className="text-xs font-medium text-amber-950">
            {confirmClear === 'all'
              ? 'Are you sure you want to clear all 3 JSON rule sets (Noise Words & Symbols, Category Groups, and Product Aliases)?'
              : `Are you sure you want to clear ${
                  activeTab === 'noise'
                    ? 'Noise Words & Strip Symbols'
                    : activeTab === 'categories'
                      ? 'Category Groups'
                      : 'Product Aliases'
                }?`}
          </p>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              disabled={clearing}
              onClick={() => setConfirmClear(null)}
              className="px-3 py-1.5 rounded-lg text-xs font-medium border border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={clearing}
              onClick={handleClearConfirmed}
              className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-amber-700 text-white hover:bg-amber-800 disabled:opacity-50"
            >
              {clearing ? 'Clearing...' : 'Confirm Clear'}
            </button>
          </div>
        </div>
      )}

      {/* Tab Switcher — 1 JSON section at a time, zero scrolling */}
      <div
        role="tablist"
        aria-label="JSON Rule Sets"
        className="inline-flex flex-wrap p-1.5 bg-white border border-slate-300 rounded-xl gap-1.5 shadow-2xs"
      >
        {[
          {
            id: 'noise' as const,
            label: `1. Noise Words & Symbols (${rules.noise_words.length + rules.strip_symbols.length})`,
            icon: Sparkles,
          },
          {
            id: 'categories' as const,
            label: `2. Category Groups (${Object.keys(rules.compatible_category_groups).length})`,
            icon: FolderTree,
          },
          {
            id: 'aliases' as const,
            label: `3. Product Aliases (${Object.keys(rules.product_aliases).length})`,
            icon: Tag,
          },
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

      {/* TAB 1: Noise Words & Strip Symbols */}
      {activeTab === 'noise' && (
        <div className="bg-white border border-slate-300 rounded-xl shadow-xs overflow-hidden">
          <div className="px-6 py-4 bg-emerald-50/80 border-b border-emerald-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-emerald-950 flex items-center gap-2">
                <BookOpen className="w-4 h-4 text-emerald-700" />
                <span>Noise Words &amp; Strip Symbols</span>
              </h2>
              <p className="text-xs text-emerald-800/80 mt-0.5">
                Removed in Stage 1 normalization so filler words and separators do not block matching.
              </p>
            </div>
            <span className="px-3 py-1 rounded-full text-xs font-semibold bg-white text-emerald-900 border border-emerald-300 shrink-0">
              Session AI Calls: {sessionApiCalls?.noise_rules ?? 0}
            </span>
          </div>

          <div className="p-6 grid grid-cols-1 md:grid-cols-2 gap-6">
            <div className="p-4 rounded-xl bg-slate-50 border border-slate-300 flex flex-col justify-between gap-3 min-h-60">
              <div className="space-y-3">
                <p className="text-xs font-semibold uppercase tracking-wider text-slate-700">
                  Noise Words ({rules.noise_words.length})
                </p>
                <div className="flex flex-wrap gap-2 max-h-48 overflow-y-auto pr-1 content-start">
                  {rules.noise_words.map((w) => (
                    <span
                      key={w}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium bg-emerald-50 text-emerald-900 border border-emerald-300"
                    >
                      {w}
                      <button
                        type="button"
                        aria-label={`Remove noise word ${w}`}
                        onClick={() =>
                          handleSaveRules({
                            ...rules,
                            noise_words: rules.noise_words.filter((x) => x !== w),
                          })
                        }
                        className="text-emerald-700 hover:text-slate-900"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </span>
                  ))}
                </div>
              </div>
              <div className="flex gap-2 pt-2 border-t border-slate-200">
                <input
                  type="text"
                  value={newNoiseWord}
                  onChange={(e) => setNewNoiseWord(e.target.value)}
                  placeholder="Add noise word..."
                  className="flex-1 px-3 py-1.5 text-xs bg-white border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#1B4332]"
                />
                <button
                  type="button"
                  onClick={() => {
                    const clean = newNoiseWord.trim().toLowerCase();
                    if (!clean) return;
                    setNewNoiseWord('');
                    handleSaveRules({
                      ...rules,
                      noise_words: [...rules.noise_words, clean],
                    });
                  }}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#1B4332] text-white hover:opacity-95"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Add
                </button>
              </div>
            </div>

            <div className="p-4 rounded-xl bg-slate-50 border border-slate-300 flex flex-col justify-between gap-3 min-h-60">
              <div className="space-y-3">
                <p className="text-xs font-semibold uppercase tracking-wider text-slate-700">
                  Strip Symbols ({rules.strip_symbols.length})
                </p>
                <div className="flex flex-wrap gap-2 max-h-48 overflow-y-auto pr-1 content-start">
                  {rules.strip_symbols.map((sym) => (
                    <span
                      key={sym}
                      className="inline-flex items-center gap-1.5 px-3 py-1 rounded-md text-xs font-mono font-semibold bg-blue-50 text-blue-900 border border-blue-300"
                    >
                      {sym}
                      <button
                        type="button"
                        aria-label={`Remove symbol ${sym}`}
                        onClick={() =>
                          handleSaveRules({
                            ...rules,
                            strip_symbols: rules.strip_symbols.filter((x) => x !== sym),
                          })
                        }
                        className="text-blue-700 hover:text-slate-900"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </span>
                  ))}
                </div>
              </div>
              <div className="flex gap-2 pt-2 border-t border-slate-200">
                <input
                  type="text"
                  value={newSymbol}
                  onChange={(e) => setNewSymbol(e.target.value)}
                  placeholder="Add symbol (e.g. ~)..."
                  className="flex-1 px-3 py-1.5 text-xs bg-white border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#1B4332]"
                />
                <button
                  type="button"
                  onClick={() => {
                    const clean = newSymbol.trim();
                    if (!clean) return;
                    setNewSymbol('');
                    handleSaveRules({
                      ...rules,
                      strip_symbols: [...rules.strip_symbols, clean],
                    });
                  }}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#1B4332] text-white hover:opacity-95"
                >
                  <Plus className="w-3.5 h-3.5" />
                  Add
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: Compatible Category Groups */}
      {activeTab === 'categories' && (
        <div className="bg-white border border-slate-300 rounded-xl shadow-xs overflow-hidden">
          <div className="px-6 py-4 bg-blue-50/80 border-b border-blue-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-blue-950 flex items-center gap-2">
                <FolderTree className="w-4 h-4 text-blue-700" />
                <span>Compatible Category Groups (Fixed Group Keys)</span>
              </h2>
              <p className="text-xs text-blue-800/80 mt-0.5">
                Categories inside the same group are treated as compatible in Stage 2. Group keys stay fixed.
              </p>
            </div>
            <span className="px-3 py-1 rounded-full text-xs font-semibold bg-white text-blue-900 border border-blue-300 shrink-0">
              Session AI Calls: {sessionApiCalls?.category_groups ?? 0}
            </span>
          </div>

          <div className="p-6 grid grid-cols-1 md:grid-cols-2 gap-4">
            {Object.entries(rules.compatible_category_groups).map(([groupKey, members]) => (
              <div
                key={groupKey}
                className="rounded-xl border border-slate-300 bg-slate-50 overflow-hidden flex flex-col"
              >
                <div className="px-4 py-2.5 bg-slate-200/70 border-b border-slate-300 flex items-center justify-between">
                  <span className="text-xs font-mono font-bold text-[#1B4332]">{groupKey}</span>
                  <span className="text-[11px] font-medium text-slate-600">
                    {members.length} categor{members.length === 1 ? 'y' : 'ies'}
                  </span>
                </div>
                <div className="p-4 space-y-3 flex-1 flex flex-col justify-between">
                  <div className="flex flex-wrap gap-1.5">
                    {members.map((m) => (
                      <span
                        key={m}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-white text-xs font-medium text-slate-800 border border-slate-300"
                      >
                        {m}
                        <button
                          type="button"
                          aria-label={`Remove ${m} from ${groupKey}`}
                          onClick={() =>
                            handleSaveRules({
                              ...rules,
                              compatible_category_groups: {
                                ...rules.compatible_category_groups,
                                [groupKey]: members.filter((x) => x !== m),
                              },
                            })
                          }
                          className="text-slate-400 hover:text-red-600"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </span>
                    ))}
                  </div>

                  <div className="flex gap-2 pt-2">
                    <input
                      type="text"
                      value={newCatInput[groupKey] ?? ''}
                      onChange={(e) =>
                        setNewCatInput({ ...newCatInput, [groupKey]: e.target.value })
                      }
                      placeholder={`Add to ${groupKey}...`}
                      className="flex-1 px-2.5 py-1.5 text-xs bg-white border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#1B4332]"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        const val = (newCatInput[groupKey] ?? '').trim().toLowerCase();
                        if (!val) return;
                        setNewCatInput({ ...newCatInput, [groupKey]: '' });
                        handleSaveRules({
                          ...rules,
                          compatible_category_groups: {
                            ...rules.compatible_category_groups,
                            [groupKey]: [...members, val],
                          },
                        });
                      }}
                      className="px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#1B4332] text-white hover:opacity-95"
                    >
                      Add
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* TAB 3: Product Aliases */}
      {activeTab === 'aliases' && (
        <div className="bg-white border border-slate-300 rounded-xl shadow-xs overflow-hidden">
          <div className="px-6 py-4 bg-sky-50 border-b border-sky-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-sky-950 flex items-center gap-2">
                <Tag className="w-4 h-4 text-sky-700" />
                <span>Product Aliases (Bidirectional Synonym Groups)</span>
              </h2>
              <p className="text-xs text-sky-900/80 mt-0.5">
                Saved synonyms resolve deterministically in Stage 1 (0.94) without AI calls.
              </p>
            </div>
            <span className="px-3 py-1 rounded-full text-xs font-semibold bg-white text-sky-900 border border-sky-300 shrink-0">
              Session AI Calls: {sessionApiCalls?.product_matching ?? 0}
            </span>
          </div>

          <div className="p-6 space-y-4">
            {/* Color Legend / Notation */}
            <div className="flex flex-wrap items-center gap-4 px-3.5 py-2.5 rounded-lg bg-slate-50 border border-slate-300 text-xs text-slate-700">
              <span className="font-semibold text-slate-800">Legend:</span>
              <span className="inline-flex items-center gap-1.5">
                <span className="px-2 py-0.5 rounded bg-teal-100 text-teal-900 border border-teal-300 font-semibold">
                  Key
                </span>
                <span>= Primary Product Name</span>
              </span>
              <span className="inline-flex items-center gap-1.5">
                <span className="px-2 py-0.5 rounded bg-sky-100 text-sky-900 border border-sky-300 font-medium">
                  Value
                </span>
                <span>= Mapped Synonyms (Bidirectional)</span>
              </span>
            </div>

            <div className="p-4 rounded-xl bg-slate-50 border border-slate-300 flex flex-col sm:flex-row gap-2.5">
              <input
                type="text"
                value={newAliasCanon}
                onChange={(e) => setNewAliasCanon(e.target.value)}
                placeholder="Primary product key (e.g. lady finger)"
                className="flex-1 px-3 py-2 text-xs bg-white border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#1B4332]"
              />
              <input
                type="text"
                value={newAliasSyn}
                onChange={(e) => setNewAliasSyn(e.target.value)}
                placeholder="Mapped synonym (e.g. bhindi)"
                className="flex-1 px-3 py-2 text-xs bg-white border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#1B4332]"
              />
              <button
                type="button"
                onClick={async () => {
                  if (!newAliasCanon.trim() || !newAliasSyn.trim()) return;
                  const updated = await api.addProductAlias(newAliasCanon, newAliasSyn);
                  setRules(updated);
                  setNewAliasCanon('');
                  setNewAliasSyn('');
                  setSavedMsg('Alias added to config/aliases.json');
                }}
                className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg text-xs font-semibold bg-[#1B4332] text-white hover:opacity-95 shrink-0"
              >
                <Plus className="w-3.5 h-3.5" />
                Add Alias
              </button>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 max-h-96 overflow-y-auto pr-1">
              {Object.entries(rules.product_aliases).map(([canon, syns]) => (
                <div
                  key={canon}
                  className="p-3 rounded-xl bg-slate-50 border border-slate-300 flex items-center justify-between gap-3 text-xs"
                >
                  <div className="flex flex-wrap items-center gap-1.5 min-w-0">
                    <span className="px-2.5 py-0.5 rounded bg-teal-100 text-teal-900 font-semibold border border-teal-300">
                      {canon}
                    </span>
                    <span className="text-slate-400 font-bold">↔</span>
                    {syns.map((s) => (
                      <span
                        key={s}
                        className="px-2.5 py-0.5 rounded bg-sky-100 text-sky-900 border border-sky-300 font-medium"
                      >
                        {s}
                      </span>
                    ))}
                  </div>
                  <button
                    type="button"
                    aria-label={`Delete alias ${canon}`}
                    onClick={() => {
                      const next = { ...rules.product_aliases };
                      delete next[canon];
                      handleSaveRules({ ...rules, product_aliases: next });
                    }}
                    className="p-1 text-slate-400 hover:text-slate-800 shrink-0"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
