import { useEffect, useState } from 'react';
import { CheckCircle2, FolderTree, Sparkles, Tag, X } from 'lucide-react';
import type { PreflightSuggestResponse, RulesConfigResponse } from '../../types/sync';

interface RuleReviewModalProps {
  open: boolean;
  mode: 'preflight' | 'aliases';
  currentRules: RulesConfigResponse | null;
  preflightData?: PreflightSuggestResponse | null;
  aiAliasCandidates?: { canonical: string; alias: string; reason: string }[];
  onSavePreflight: (
    approvedNoiseWords: string[],
    approvedCategoryMaps: Record<string, string>,
  ) => Promise<void>;
  onSaveAliases: (pairs: { canonical: string; alias: string }[]) => Promise<void>;
  onClose: () => void;
}

export function RuleReviewModal({
  open,
  mode,
  currentRules,
  preflightData,
  aiAliasCandidates = [],
  onSavePreflight,
  onSaveAliases,
  onClose,
}: RuleReviewModalProps) {
  const [selectedNoise, setSelectedNoise] = useState<string[]>([]);
  const [catMappings, setCatMappings] = useState<Record<string, { group: string; enabled: boolean }>>({});
  const [selectedAliases, setSelectedAliases] = useState<Record<string, boolean>>({});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    if (mode === 'preflight' && preflightData) {
      setSelectedNoise(preflightData.noise_suggestion?.suggested_noise_words ?? []);
      const initCats: Record<string, { group: string; enabled: boolean }> = {};
      for (const m of preflightData.category_suggestion?.mappings ?? []) {
        initCats[m.category] = { group: m.suggested_group, enabled: true };
      }
      setCatMappings(initCats);
    }
    if (mode === 'aliases') {
      const initAliases: Record<string, boolean> = {};
      for (const item of aiAliasCandidates) {
        initAliases[`${item.canonical}|${item.alias}`] = true;
      }
      setSelectedAliases(initAliases);
    }
  }, [open, mode, preflightData, aiAliasCandidates]);

  if (!open) return null;

  const existingGroupKeys = Object.keys(currentRules?.compatible_category_groups ?? {});
  const aiGroupKeys = Array.from(
    new Set(
      Object.values(catMappings)
        .filter((v) => v.enabled && v.group.trim())
        .map((v) => v.group.trim()),
    ),
  );
  const allGroupKeys = Array.from(new Set([...existingGroupKeys, ...aiGroupKeys]));

  const handleConfirmPreflight = async () => {
    setSaving(true);
    try {
      const approvedMaps: Record<string, string> = {};
      for (const [cat, info] of Object.entries(catMappings)) {
        if (info.enabled && info.group.trim()) {
          approvedMaps[cat] = info.group.trim().toLowerCase();
        }
      }
      await onSavePreflight(selectedNoise, approvedMaps);
    } finally {
      setSaving(false);
    }
  };

  const handleConfirmAliases = async () => {
    setSaving(true);
    try {
      const pairs = aiAliasCandidates
        .filter((a) => selectedAliases[`${a.canonical}|${a.alias}`])
        .map((a) => ({ canonical: a.canonical, alias: a.alias }));
      await onSaveAliases(pairs);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="rule-review-modal-title"
    >
      <div className="bg-white border border-slate-300 rounded-2xl shadow-xl max-w-4xl w-full max-h-[88vh] flex flex-col overflow-hidden">
        {/* Header */}
        <div className="px-6 py-4 bg-slate-100 border-b border-slate-300 flex items-center justify-between gap-4">
          <div>
            <h2
              id="rule-review-modal-title"
              className="text-base font-semibold text-slate-900 flex items-center gap-2"
            >
              <Sparkles className="w-4 h-4 text-[#1B4332]" />
              <span>
                {mode === 'preflight'
                  ? 'Review AI-Suggested Rules (Noise Words & Category Groups)'
                  : 'Review AI-Suggested Product Aliases'}
              </span>
            </h2>
            <p className="text-xs text-slate-600 mt-0.5">
              Saved rules appear in <strong>black text</strong>; newly generated AI suggestions are
              highlighted in{' '}
              <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-950 border border-amber-400 font-semibold">
                yellow
              </span>{' '}
              for your review.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close review modal"
            className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-200 hover:text-slate-900"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body */}
        <div className="p-6 overflow-y-auto space-y-6 flex-1">
          {mode === 'preflight' && (
            <>
              {/* 1. Noise Words Review */}
              <div className="rounded-xl border border-slate-300 overflow-hidden">
                <div className="px-4 py-2.5 bg-slate-50 border-b border-slate-300 flex items-center justify-between">
                  <span className="text-xs font-semibold uppercase tracking-wider text-slate-800">
                    1. Noise Words
                  </span>
                  <span className="text-[11px] text-slate-600">
                    Uncheck any real product word before saving
                  </span>
                </div>
                <div className="p-4 space-y-3">
                  {currentRules && currentRules.noise_words.length > 0 && (
                    <div>
                      <p className="text-[11px] font-medium text-slate-500 mb-1.5">
                        Already Persisted (Black):
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        {currentRules.noise_words.map((w) => (
                          <span
                            key={w}
                            className="px-2.5 py-1 rounded-md text-xs bg-white text-slate-900 border border-slate-300"
                          >
                            {w}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  <div>
                    <p className="text-[11px] font-medium text-amber-900 mb-1.5">
                      New AI Suggestions (Yellow — Review &amp; Confirm):
                    </p>
                    {(preflightData?.noise_suggestion?.suggested_noise_words ?? []).length === 0 ? (
                      <p className="text-xs text-slate-500">No new noise words suggested.</p>
                    ) : preflightData?.noise_suggestion?.batches &&
                      preflightData.noise_suggestion.batches.length > 0 ? (
                      <div className="max-h-52 overflow-y-auto pr-1 space-y-3">
                        {preflightData.noise_suggestion.batches
                          .filter((b) => b.suggested_noise_words.length > 0)
                          .map((b) => (
                            <div
                              key={b.batch_index}
                              className="p-2.5 rounded-lg bg-amber-50/40 border border-amber-200/80 space-y-2"
                            >
                              <p className="text-[11px] font-medium text-amber-900">
                                {b.batch_index === 0
                                  ? `Batch 1 · Most frequent words`
                                  : `Batch ${b.batch_index + 1} · Next batch words`}
                                {b.min_count > 0
                                  ? ` (min count: ${b.min_count}${
                                      b.max_count > b.min_count ? `–${b.max_count}` : ''
                                    })`
                                  : ''}
                              </p>
                              <div className="flex flex-wrap gap-2">
                                {b.suggested_noise_words.map((w) => {
                                  const checked = selectedNoise.includes(w);
                                  return (
                                    <label
                                      key={w}
                                      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs border cursor-pointer ${
                                        checked
                                          ? 'bg-amber-100 text-amber-950 border-amber-400 font-semibold'
                                          : 'bg-slate-50 text-slate-400 border-slate-200 line-through'
                                      }`}
                                    >
                                      <input
                                        type="checkbox"
                                        checked={checked}
                                        onChange={(e) =>
                                          setSelectedNoise(
                                            e.target.checked
                                              ? [...selectedNoise, w]
                                              : selectedNoise.filter((x) => x !== w),
                                          )
                                        }
                                      />
                                      <span>{w}</span>
                                    </label>
                                  );
                                })}
                              </div>
                            </div>
                          ))}
                      </div>
                    ) : (
                      <div className="flex flex-wrap gap-2">
                        {(preflightData?.noise_suggestion?.suggested_noise_words ?? []).map((w) => {
                          const checked = selectedNoise.includes(w);
                          return (
                            <label
                              key={w}
                              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs border cursor-pointer ${
                                checked
                                  ? 'bg-amber-100 text-amber-950 border-amber-400 font-semibold'
                                  : 'bg-slate-50 text-slate-400 border-slate-200 line-through'
                              }`}
                            >
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={(e) =>
                                  setSelectedNoise(
                                    e.target.checked
                                      ? [...selectedNoise, w]
                                      : selectedNoise.filter((x) => x !== w),
                                  )
                                }
                              />
                              <span>{w}</span>
                            </label>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </div>
              </div>

              {/* 2. Category Groups Review */}
              <div className="rounded-xl border border-slate-300 overflow-hidden">
                <div className="px-4 py-2.5 bg-slate-50 border-b border-slate-300 flex items-center justify-between">
                  <span className="text-xs font-semibold uppercase tracking-wider text-slate-800 flex items-center gap-1.5">
                    <FolderTree className="w-3.5 h-3.5" />
                    <span>2. Category Groups (Preview &amp; Reassign)</span>
                  </span>
                  <span className="text-[11px] text-slate-600">
                    Reassign any yellow category or edit its group name
                  </span>
                </div>

                <div className="p-4 space-y-4">
                  {/* Live Merged Preview by Group (scrollable) */}
                  <div className="max-h-56 overflow-y-auto pr-1 grid grid-cols-1 md:grid-cols-2 gap-3">
                    {allGroupKeys.map((gKey) => {
                      const isNewGroup = !existingGroupKeys.includes(gKey);
                      const savedMembers = currentRules?.compatible_category_groups[gKey] ?? [];
                      const aiMembers = Object.entries(catMappings)
                        .filter(([, info]) => info.enabled && info.group === gKey)
                        .map(([cat]) => cat);

                      return (
                        <div
                          key={gKey}
                          className={`p-3 rounded-xl border ${
                            isNewGroup
                              ? 'bg-amber-50/70 border-amber-400'
                              : 'bg-slate-50 border-slate-300'
                          }`}
                        >
                          <p
                            className={`text-xs font-mono font-bold mb-2 ${
                              isNewGroup ? 'text-amber-950' : 'text-slate-900'
                            }`}
                          >
                            {gKey} {isNewGroup && '(New AI Group)'}
                          </p>
                          <div className="flex flex-wrap gap-1.5">
                            {savedMembers.map((m) => (
                              <span
                                key={m}
                                className="px-2 py-0.5 rounded bg-white text-slate-900 border border-slate-300 text-xs"
                              >
                                {m}
                              </span>
                            ))}
                            {aiMembers.map((m) => (
                              <span
                                key={m}
                                className="px-2 py-0.5 rounded bg-amber-100 text-amber-950 border border-amber-400 text-xs font-semibold"
                              >
                                {m}
                              </span>
                            ))}
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  {/* Editable Assignments Table for AI-Mapped Categories (scrollable) */}
                  {Object.keys(catMappings).length > 0 && (
                    <div className="border border-slate-300 rounded-xl max-h-56 overflow-y-auto">
                      <table className="w-full text-xs text-left">
                        <thead className="sticky top-0 z-10 bg-slate-100 text-slate-700 border-b border-slate-300">
                          <tr>
                            <th className="px-3 py-2">Include</th>
                            <th className="px-3 py-2">New Category</th>
                            <th className="px-3 py-2">Assigned Group (Editable)</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-200">
                          {Object.entries(catMappings).map(([cat, info]) => (
                            <tr key={cat} className="bg-amber-50/40">
                              <td className="px-3 py-2">
                                <input
                                  type="checkbox"
                                  checked={info.enabled}
                                  onChange={(e) =>
                                    setCatMappings({
                                      ...catMappings,
                                      [cat]: { ...info, enabled: e.target.checked },
                                    })
                                  }
                                />
                              </td>
                              <td className="px-3 py-2 font-semibold text-amber-950">{cat}</td>
                              <td className="px-3 py-2">
                                <input
                                  type="text"
                                  list="existing-group-keys"
                                  value={info.group}
                                  disabled={!info.enabled}
                                  onChange={(e) =>
                                    setCatMappings({
                                      ...catMappings,
                                      [cat]: { ...info, group: e.target.value },
                                    })
                                  }
                                  className="w-full px-2.5 py-1 bg-white border border-slate-300 rounded text-xs font-mono"
                                />
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      <datalist id="existing-group-keys">
                        {allGroupKeys.map((g) => (
                          <option key={g} value={g} />
                        ))}
                      </datalist>
                    </div>
                  )}
                </div>
              </div>
            </>
          )}

          {mode === 'aliases' && (
            <div className="rounded-xl border border-slate-300 overflow-hidden">
              <div className="px-4 py-2.5 bg-slate-50 border-b border-slate-300 flex items-center justify-between">
                <span className="text-xs font-semibold uppercase tracking-wider text-slate-800 flex items-center gap-1.5">
                  <Tag className="w-3.5 h-3.5" />
                  <span>AI-Discovered Product Aliases</span>
                </span>
              </div>
              <div className="p-4 space-y-2.5">
                {aiAliasCandidates.length === 0 ? (
                  <p className="text-xs text-slate-500">No new AI alias pairs to review.</p>
                ) : (
                  aiAliasCandidates.map((item) => {
                    const key = `${item.canonical}|${item.alias}`;
                    const checked = Boolean(selectedAliases[key]);
                    return (
                      <label
                        key={key}
                        className={`p-3 rounded-xl border flex items-center justify-between gap-3 text-xs cursor-pointer ${
                          checked
                            ? 'bg-amber-50 border-amber-400'
                            : 'bg-slate-50 border-slate-200 opacity-60'
                        }`}
                      >
                        <div className="flex items-center gap-2.5">
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={(e) =>
                              setSelectedAliases({ ...selectedAliases, [key]: e.target.checked })
                            }
                          />
                          <span className="px-2 py-0.5 rounded bg-amber-100 text-amber-950 border border-amber-400 font-semibold">
                            {item.canonical}
                          </span>
                          <span className="text-slate-500 font-bold">↔</span>
                          <span className="px-2 py-0.5 rounded bg-amber-100 text-amber-950 border border-amber-400 font-semibold">
                            {item.alias}
                          </span>
                        </div>
                        <span className="text-slate-600">{item.reason}</span>
                      </label>
                    );
                  })
                )}
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-4 bg-slate-50 border-t border-slate-300 flex justify-end gap-2.5">
          <button
            type="button"
            disabled={saving}
            onClick={onClose}
            className="px-4 py-2 rounded-lg text-xs font-semibold text-slate-700 bg-slate-200 hover:bg-slate-300"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={mode === 'preflight' ? handleConfirmPreflight : handleConfirmAliases}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-semibold text-white bg-[#1B4332] hover:opacity-95 disabled:opacity-50"
          >
            <CheckCircle2 className="w-3.5 h-3.5" />
            <span>{saving ? 'Saving...' : 'Approve & Save to JSON'}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
