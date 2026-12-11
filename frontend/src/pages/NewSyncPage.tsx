import { useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Loader2,
  Minus,
  Play,
  Search,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { FileDropzone } from '../components/common/FileDropzone';
import { RuleReviewModal } from '../components/common/RuleReviewModal';
import { StatusBadge } from '../components/common/StatusBadge';
import { api } from '../services/api';
import type {
  CatalogueColumnMapping,
  FarmerColumnMapping,
  MatchResult,
  NavPage,
  PreflightSuggestResponse,
  RulesConfigResponse,
  SyncSessionState,
} from '../types/sync';

interface NewSyncPageProps {
  session: SyncSessionState | null;
  onSessionChange: (session: SyncSessionState | null) => void;
  aiConfigured: boolean;
  onNavigate: (page: NavPage) => void;
}

type WizardStep = 1 | 2 | 3 | 4;
type ResultFilter = 'all' | 'auto_matched' | 'ai_assisted' | 'manual_review' | 'unmatched' | 'invalid';

export function NewSyncPage({
  session,
  onSessionChange,
  aiConfigured,
  onNavigate,
}: NewSyncPageProps) {
  const initialStep: WizardStep = session?.plan
    ? 4
    : session
      ? 2
      : 1;

  const [step, setStep] = useState<WizardStep>(initialStep);
  const [catFile, setCatFile] = useState<File | null>(null);
  const [farmerFile, setFarmerFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [useAi, setUseAi] = useState(false);
  const [showMappings, setShowMappings] = useState(false);
  const [catMapping, setCatMapping] = useState<CatalogueColumnMapping | null>(
    session?.catalogue_mapping ?? null,
  );
  const [farmerMapping, setFarmerMapping] = useState<FarmerColumnMapping | null>(
    session?.farmer_mapping ?? null,
  );
  const [resultFilter, setResultFilter] = useState<ResultFilter>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [preflightLoading, setPreflightLoading] = useState(false);
  const [preflightResult, setPreflightResult] = useState<PreflightSuggestResponse | null>(null);
  const [currentRules, setCurrentRules] = useState<RulesConfigResponse | null>(null);
  const [reviewModalMode, setReviewModalMode] = useState<'preflight' | 'aliases' | null>(null);
  const [rulesSavedNotice, setRulesSavedNotice] = useState<string | null>(null);

  const handlePreflightSuggest = async () => {
    if (!session) return;
    setPreflightLoading(true);
    setError(null);
    setRulesSavedNotice(null);
    try {
      const [rulesRes, res] = await Promise.all([
        api.getRules(),
        api.suggestPreflightRules(session.session_id, 'both'),
      ]);
      setCurrentRules(rulesRes);
      setPreflightResult(res);
      setReviewModalMode('preflight');
      onSessionChange({ ...session, session_api_calls: res.session_api_calls });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Pre-flight AI suggestion failed.');
    } finally {
      setPreflightLoading(false);
    }
  };

  const handleApprovePreflightRules = async (
    approvedNoiseWords: string[],
    approvedCategoryMaps: Record<string, string>,
  ) => {
    setError(null);
    try {
      const current = await api.getRules();
      const nextGroups = { ...current.compatible_category_groups };
      for (const [cat, grp] of Object.entries(approvedCategoryMaps)) {
        if (!grp) continue;
        const existing = nextGroups[grp] ?? [];
        if (!existing.includes(cat.toLowerCase())) {
          nextGroups[grp] = [...existing, cat.toLowerCase()];
        }
      }
      await api.updateRules({
        noise_words: [...current.noise_words, ...approvedNoiseWords],
        strip_symbols: current.strip_symbols,
        compatible_category_groups: nextGroups,
        product_aliases: current.product_aliases,
      });
      setReviewModalMode(null);
      setPreflightResult(null);
      setRulesSavedNotice('Approved rules saved to config/aliases.json for this sync.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save approved rules.');
    }
  };

  const handleSaveAiAliases = async (pairs: { canonical: string; alias: string }[]) => {
    for (const p of pairs) {
      await api.addProductAlias(p.canonical, p.alias);
    }
    setReviewModalMode(null);
    setRulesSavedNotice(`Saved ${pairs.length} AI-discovered alias pair(s) to config/aliases.json.`);
  };

  const handleUpload = async () => {
    if (!catFile || !farmerFile) return;
    setUploading(true);
    setError(null);
    try {
      const uploaded = await api.uploadWorkbooks(catFile, farmerFile);
      onSessionChange(uploaded);
      setCatMapping(uploaded.catalogue_mapping);
      setFarmerMapping(uploaded.farmer_mapping);
      setStep(2);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to upload workbooks.');
    } finally {
      setUploading(false);
    }
  };

  const handleRunMatching = async () => {
    if (!session) return;
    setStep(3);
    setRunning(true);
    setError(null);
    try {
      const updated = await api.runMatching(session.session_id, {
        use_ai: useAi && aiConfigured,
        catalogue_mapping: catMapping ?? undefined,
        farmer_mapping: farmerMapping ?? undefined,
      });
      onSessionChange(updated);
      setStep(4);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Matching failed.');
      setStep(2);
    } finally {
      setRunning(false);
    }
  };

  const filteredMatches = useMemo(() => {
    if (!session) return [];
    const q = searchQuery.trim().toLowerCase();
    return session.matches.filter((m) => {
      if (resultFilter === 'auto_matched' && m.review_status !== 'auto_matched') return false;
      if (resultFilter === 'ai_assisted' && m.match_method !== 'ai_assisted') return false;
      if (resultFilter === 'manual_review' && m.review_status !== 'manual_review') return false;
      if (resultFilter === 'unmatched' && m.review_status !== 'unmatched') return false;
      if (q) {
        const hay = `${m.source_product} ${m.product_identifier ?? ''} ${
          m.selected_catalogue_product?.parent_product_name ?? ''
        }`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [session, resultFilter, searchQuery]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900 tracking-tight">
            New Synchronization
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Upload both Excel workbooks, inspect schemas, and run staged product matching.
          </p>
        </div>
      </div>

      {/* Stepper */}
      <nav aria-label="Sync workflow steps" className="bg-white border border-slate-200 rounded-xl p-3">
        <ol className="grid grid-cols-2 sm:grid-cols-4 gap-2">
          {[
            { num: 1 as const, label: '1. Upload Files' },
            { num: 2 as const, label: '2. Preview & Validate' },
            { num: 3 as const, label: '3. Matching Progress' },
            { num: 4 as const, label: '4. Results' },
          ].map((s) => {
            const active = step === s.num;
            const clickable =
              s.num === 1 || (s.num === 2 && Boolean(session)) || (s.num === 4 && Boolean(session?.plan));
            return (
              <li key={s.num}>
                <button
                  type="button"
                  disabled={!clickable}
                  onClick={() => clickable && setStep(s.num)}
                  className={`w-full px-3 py-2 rounded-lg text-xs font-medium text-left transition-colors ${
                    active
                      ? 'bg-[#1B4332] text-white'
                      : clickable
                        ? 'bg-slate-50 text-slate-700 hover:bg-slate-100'
                        : 'bg-slate-50 text-slate-300 cursor-not-allowed'
                  }`}
                >
                  {s.label}
                </button>
              </li>
            );
          })}
        </ol>
      </nav>

      {error && (
        <div className="p-4 rounded-xl bg-red-50 border border-red-200 text-sm text-red-800">
          {error}
        </div>
      )}

      {/* Step 1: Upload */}
      {step === 1 && (
        <div className="space-y-5">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <FileDropzone
              inputId="catalogue-file-input"
              title="Existing Product Catalogue"
              description="Master catalogue workbook containing SKU, Sale Price, MRP, Stock, and units."
              file={catFile}
              onSelect={setCatFile}
            />
            <FileDropzone
              inputId="farmer-file-input"
              title="Incoming Farmer Extract"
              description="Supplier delivery workbook with Delivered Quantity, Pack Size, Sale Price, and MRP."
              file={farmerFile}
              onSelect={setFarmerFile}
            />
          </div>

          <div className="flex justify-end">
            <button
              type="button"
              disabled={!catFile || !farmerFile || uploading}
              onClick={handleUpload}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg text-sm font-medium text-white bg-gradient-to-r from-[#1B4332] to-[#2D6A4F] disabled:opacity-40 disabled:cursor-not-allowed hover:opacity-95"
            >
              {uploading ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>Validating Workbooks...</span>
                </>
              ) : (
                <>
                  <span>Upload & Inspect Workbooks</span>
                  <ArrowRight className="w-4 h-4" />
                </>
              )}
            </button>
          </div>
        </div>
      )}

      {/* Step 2: Preview & Validate */}
      {step === 2 && session && (
        <div className="space-y-5">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-900">
                  Catalogue: {session.catalogue_filename}
                </h2>
                <StatusBadge label={`${session.catalogue_total_rows} rows`} tone="info" />
              </div>
              <p className="text-xs text-slate-500">
                Columns ({session.catalogue_columns.length}): {session.catalogue_columns.join(', ')}
              </p>
              {session.catalogue_issues.length > 0 && (
                <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-900 space-y-1">
                  <p className="font-medium flex items-center gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5" />
                    {session.catalogue_issues.length} data-quality notice(s)
                  </p>
                  <p className="text-amber-800">{session.catalogue_issues[0].message}</p>
                </div>
              )}
              <div className="overflow-x-auto border border-slate-200 rounded-lg">
                <table className="w-full text-xs text-left">
                  <thead className="bg-slate-50 text-slate-600 border-b border-slate-200">
                    <tr>
                      <th className="px-3 py-2">SKU</th>
                      <th className="px-3 py-2">Product</th>
                      <th className="px-3 py-2">Pack</th>
                      <th className="px-3 py-2 text-right">Stock</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {session.catalogue_sample_rows.map((r, i) => (
                      <tr key={i}>
                        <td className="px-3 py-2 font-mono">{String(r.item_code ?? '')}</td>
                        <td className="px-3 py-2">{String(r.parent_product_name ?? '')}</td>
                        <td className="px-3 py-2">
                          {String(r.quantity ?? '')} {String(r.unit ?? '')}
                        </td>
                        <td className="px-3 py-2 text-right tabular-nums">{String(r.stock ?? '')}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-900">
                  Farmer Extract: {session.farmer_filename}
                </h2>
                <StatusBadge label={`${session.farmer_total_rows} rows`} tone="info" />
              </div>
              <p className="text-xs text-slate-500">
                Columns ({session.farmer_columns.length}): {session.farmer_columns.join(', ')}
              </p>
              {session.farmer_issues.length === 0 ? (
                <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-800 flex items-center gap-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  All incoming rows passed schema and numeric validation.
                </div>
              ) : (
                <div className="p-3 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-900">
                  {session.farmer_issues.length} validation warning(s) detected.
                </div>
              )}
              <div className="overflow-x-auto border border-slate-200 rounded-lg">
                <table className="w-full text-xs text-left">
                  <thead className="bg-slate-50 text-slate-600 border-b border-slate-200">
                    <tr>
                      <th className="px-3 py-2">Product</th>
                      <th className="px-3 py-2">Category</th>
                      <th className="px-3 py-2">Pack</th>
                      <th className="px-3 py-2 text-right">Packs</th>
                      <th className="px-3 py-2 text-right">Sale / MRP</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {session.farmer_sample_rows.slice(0, 5).map((r, i) => (
                      <tr key={i}>
                        <td className="px-3 py-2 font-medium">{String(r.product_name ?? '')}</td>
                        <td className="px-3 py-2 text-slate-600">{String(r.product_category ?? '')}</td>
                        <td className="px-3 py-2">
                          {String(r.pack_size ?? '')} {String(r.unit ?? '')}
                        </td>
                        <td className="px-3 py-2 text-right tabular-nums">{String(r.count_of_pack ?? '')}</td>
                        <td className="px-3 py-2 text-right tabular-nums">
                          ₹{String(r.sale_price ?? '')} / ₹{String(r.mrp ?? '')}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          {/* Progressive disclosure: Column Mappings */}
          {catMapping && farmerMapping && (
            <div className="bg-white border border-slate-200 rounded-xl p-4">
              <button
                type="button"
                onClick={() => setShowMappings((v) => !v)}
                className="w-full flex items-center justify-between text-sm font-medium text-slate-800"
              >
                <span>Column Mappings (Auto-detected)</span>
                {showMappings ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
              </button>
              {showMappings && (
                <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-6 pt-4 border-t border-slate-200 text-xs">
                  <div className="space-y-2">
                    <p className="font-semibold text-slate-700">Catalogue Columns</p>
                    {(['parent_product_name', 'item_code', 'sale_price', 'mrp', 'stock'] as const).map((field) => (
                      <label key={field} className="flex items-center justify-between gap-2">
                        <span className="text-slate-600">{field}</span>
                        <select
                          value={catMapping[field]}
                          onChange={(e) => setCatMapping({ ...catMapping, [field]: e.target.value })}
                          className="border border-slate-300 rounded px-2 py-1 bg-white"
                        >
                          {session.catalogue_columns.map((c) => (
                            <option key={c} value={c}>{c}</option>
                          ))}
                        </select>
                      </label>
                    ))}
                  </div>
                  <div className="space-y-2">
                    <p className="font-semibold text-slate-700">Farmer Extract Columns</p>
                    {(['product_name', 'delivered_quantity', 'pack_size', 'count_of_pack', 'sale_price', 'mrp'] as const).map((field) => (
                      <label key={field} className="flex items-center justify-between gap-2">
                        <span className="text-slate-600">{field}</span>
                        <select
                          value={farmerMapping[field]}
                          onChange={(e) => setFarmerMapping({ ...farmerMapping, [field]: e.target.value })}
                          className="border border-slate-300 rounded px-2 py-1 bg-white"
                        >
                          {session.farmer_columns.map((c) => (
                            <option key={c} value={c}>{c}</option>
                          ))}
                        </select>
                      </label>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Pre-Flight Rules Check (Before Stage 1) */}
          <div className="bg-white border border-slate-300 rounded-xl shadow-xs overflow-hidden">
            <div className="px-5 py-3.5 bg-blue-50/70 border-b border-blue-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <div>
                <h3 className="text-sm font-semibold text-blue-950">
                  Pre-Flight Rules Check (Pre-Filtered Before AI)
                </h3>
                <p className="text-xs text-blue-900/80">
                  Unmapped categories:{' '}
                  <strong>{session.preflight_unmapped_categories.length}</strong> · Repeated
                  candidate filler words:{' '}
                  <strong>{session.preflight_candidate_words.length}</strong>
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-white text-blue-900 border border-blue-300">
                  Noise AI Calls: {session.session_api_calls?.noise_rules ?? 0}
                </span>
                <span className="px-2.5 py-1 rounded-full text-[11px] font-semibold bg-white text-blue-900 border border-blue-300">
                  Category AI Calls: {session.session_api_calls?.category_groups ?? 0}
                </span>
                <button
                  type="button"
                  disabled={
                    !aiConfigured ||
                    preflightLoading ||
                    (session.preflight_unmapped_categories.length === 0 &&
                      session.preflight_candidate_words.length === 0)
                  }
                  onClick={handlePreflightSuggest}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-[#1B4332] text-white hover:opacity-95 disabled:opacity-40"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>{preflightLoading ? 'Analyzing...' : 'AI Suggest New Rules'}</span>
                </button>
              </div>
            </div>

            {(rulesSavedNotice || preflightResult) && (
              <div className="p-3 bg-slate-50 border-t border-slate-200 flex items-center justify-between gap-3 text-xs">
                {rulesSavedNotice ? (
                  <span className="text-emerald-800 font-medium">{rulesSavedNotice}</span>
                ) : (
                  <span className="text-amber-900 font-medium">
                    AI suggestions ready for review.
                  </span>
                )}
                {preflightResult && (
                  <button
                    type="button"
                    onClick={() => setReviewModalMode('preflight')}
                    className="px-3 py-1 rounded-lg bg-amber-100 text-amber-950 border border-amber-400 font-semibold hover:bg-amber-200"
                  >
                    Open Review Popup
                  </button>
                )}
              </div>
            )}
          </div>

          {/* Matching Options + Run CTA */}
          <div className="bg-white border border-slate-200 rounded-xl p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <label className="flex items-center gap-2.5 text-sm text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={useAi}
                disabled={!aiConfigured}
                onChange={(e) => setUseAi(e.target.checked)}
                className="rounded border-slate-300 text-[#1B4332] focus:ring-[#1B4332]"
              />
              <Sparkles className="w-4 h-4 text-[#1B4332]" />
              <span>
                Enable AI-assisted semantic matching for unresolved products
                {!aiConfigured && ' (API key not configured)'}
              </span>
            </label>

            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setStep(1)}
                className="px-4 py-2 rounded-lg text-sm font-medium text-slate-700 bg-slate-100 hover:bg-slate-200"
              >
                Back
              </button>
              <button
                type="button"
                onClick={handleRunMatching}
                disabled={running}
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg text-sm font-medium text-white bg-gradient-to-r from-[#1B4332] to-[#2D6A4F] hover:opacity-95"
              >
                <Play className="w-4 h-4" />
                <span>Run Reconciliation</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Step 3: Matching Progress */}
      {step === 3 && (
        <div className="bg-white border border-slate-200 rounded-xl p-6 space-y-4">
          <div className="flex items-center gap-3">
            <Loader2 className="w-5 h-5 text-[#1B4332] animate-spin" />
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Running Product Reconciliation...
              </h2>
              <p className="text-xs text-slate-500">
                Executing staged normalization, variant validation, and matching pipeline.
              </p>
            </div>
          </div>
          <div className="space-y-2.5 pt-2">
            {(session?.stages ?? []).map((st) => (
              <div
                key={st.key}
                className="flex items-center justify-between p-3 rounded-lg bg-slate-50 border border-slate-200 text-sm"
              >
                <span className="font-medium text-slate-800">{st.label}</span>
                <span className="text-xs text-slate-500">{st.detail || 'Processing...'}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Step 4: Reconciliation Results */}
      {step === 4 && session?.plan && (
        <div className="space-y-5">
          {session.ai_batch_summary && (
            <div className="p-3 rounded-xl bg-blue-50 border border-blue-200 text-xs text-blue-900 flex flex-wrap items-center justify-between gap-2">
              <span>
                <strong>AI Batch Engine:</strong> {session.ai_batch_summary.batches_succeeded}/
                {session.ai_batch_summary.batches_total} batch(es) succeeded
                {session.ai_batch_summary.model_used
                  ? ` using ${session.ai_batch_summary.model_used}`
                  : ''}
                .
              </span>
              <span className="font-semibold">
                Session AI Matching Calls: {session.ai_batch_summary.api_calls_used}
              </span>
              {session.matches.some(
                (m) => m.match_method === 'ai_assisted' && m.selected_catalogue_product,
              ) && (
                <button
                  type="button"
                  onClick={async () => {
                    const rulesRes = await api.getRules();
                    setCurrentRules(rulesRes);
                    setReviewModalMode('aliases');
                  }}
                  className="px-3 py-1 rounded-lg bg-amber-100 text-amber-950 border border-amber-400 font-semibold hover:bg-amber-200"
                >
                  Review &amp; Save AI Aliases
                </button>
              )}
            </div>
          )}
          {/* Pipeline Stages Summary */}
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
            <button
              type="button"
              onClick={() => setResultFilter('all')}
              className={`p-3.5 rounded-xl border text-left transition-colors ${
                resultFilter === 'all' ? 'border-[#1B4332] bg-[#E9F5EE]/50' : 'border-slate-200 bg-white'
              }`}
            >
              <p className="text-xs text-slate-500">All Incoming</p>
              <p className="mt-1 text-xl font-semibold text-slate-900">{session.matches.length}</p>
            </button>
            <button
              type="button"
              onClick={() => setResultFilter('auto_matched')}
              className={`p-3.5 rounded-xl border text-left transition-colors ${
                resultFilter === 'auto_matched' ? 'border-emerald-600 bg-emerald-50/60' : 'border-slate-200 bg-white'
              }`}
            >
              <p className="text-xs text-emerald-700">Auto-Matched</p>
              <p className="mt-1 text-xl font-semibold text-emerald-900">
                {session.plan.proposed_updates.length}
              </p>
            </button>
            <button
              type="button"
              onClick={() => setResultFilter('manual_review')}
              className={`p-3.5 rounded-xl border text-left transition-colors ${
                resultFilter === 'manual_review' ? 'border-amber-500 bg-amber-50/60' : 'border-slate-200 bg-white'
              }`}
            >
              <p className="text-xs text-amber-700">Manual Review</p>
              <p className="mt-1 text-xl font-semibold text-amber-900">
                {session.plan.manual_review_records.length}
              </p>
            </button>
            <button
              type="button"
              onClick={() => setResultFilter('unmatched')}
              className={`p-3.5 rounded-xl border text-left transition-colors ${
                resultFilter === 'unmatched' ? 'border-red-500 bg-red-50/60' : 'border-slate-200 bg-white'
              }`}
            >
              <p className="text-xs text-red-700">Unmatched</p>
              <p className="mt-1 text-xl font-semibold text-red-900">
                {session.plan.unmatched_records.length}
              </p>
            </button>
            <button
              type="button"
              onClick={() => setResultFilter('invalid')}
              className={`p-3.5 rounded-xl border text-left transition-colors ${
                resultFilter === 'invalid' ? 'border-red-600 bg-red-50/60' : 'border-slate-200 bg-white'
              }`}
            >
              <p className="text-xs text-slate-600">Invalid / Conflict</p>
              <p className="mt-1 text-xl font-semibold text-slate-900">
                {session.plan.invalid_records.length}
              </p>
            </button>
          </div>

          {/* Search & Actions */}
          <div className="bg-white border border-slate-200 rounded-xl shadow-xs overflow-hidden">
            <div className="p-4 border-b border-slate-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <div className="relative flex-1 max-w-sm">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search incoming product or SKU..."
                  aria-label="Search reconciliation results"
                  className="w-full pl-9 pr-3 py-1.5 text-sm border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#1B4332]"
                />
              </div>

              <div className="flex items-center gap-2.5">
                {session.plan.manual_review_records.length > 0 && (
                  <button
                    type="button"
                    onClick={() => onNavigate('match-review')}
                    className="px-4 py-2 rounded-lg text-xs font-medium bg-amber-100 text-amber-900 hover:bg-amber-200"
                  >
                    Review {session.plan.manual_review_records.length} Uncertain Match(es)
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => onNavigate('update-preview')}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-medium text-white bg-[#1B4332] hover:opacity-95"
                >
                  <span>Preview Updates</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>

            {resultFilter === 'invalid' ? (
              <div className="overflow-x-auto">
                <table className="w-full text-sm text-left">
                  <thead className="bg-slate-50 text-xs uppercase text-slate-500 border-b border-slate-200">
                    <tr>
                      <th className="px-4 py-3">Row</th>
                      <th className="px-4 py-3">Product</th>
                      <th className="px-4 py-3">SKU</th>
                      <th className="px-4 py-3">Reason</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {session.plan.invalid_records.length === 0 ? (
                      <tr>
                        <td colSpan={4} className="px-4 py-8 text-center text-xs text-slate-500">
                          No invalid or conflicting records detected.
                        </td>
                      </tr>
                    ) : (
                      session.plan.invalid_records.map((inv, idx) => (
                        <tr key={idx}>
                          <td className="px-4 py-3">{inv.excel_row}</td>
                          <td className="px-4 py-3 font-medium">{inv.source_product}</td>
                          <td className="px-4 py-3 font-mono text-xs">{inv.item_code ?? '—'}</td>
                          <td className="px-4 py-3 text-red-700 text-xs">{inv.reason}</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm text-left">
                  <thead className="bg-slate-50 text-xs uppercase text-slate-500 border-b border-slate-200">
                    <tr>
                      <th className="px-4 py-3">Incoming ↔ Catalogue Product</th>
                      <th className="px-4 py-3">Name Check</th>
                      <th className="px-4 py-3">Category Check</th>
                      <th className="px-4 py-3">Unit &amp; Pack Check</th>
                      <th className="px-4 py-3">Status</th>
                      <th className="px-4 py-3">Stock / Gate</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {filteredMatches.map((m: MatchResult) => {
                      const c = m.checks;
                      const nameStatus = c?.name_status ?? (m.confidence_score >= 0.88 ? 'passed' : m.confidence_score >= 0.65 ? 'review' : 'failed');
                      const nameDetail = c?.name_method_detail ?? `${m.match_method.replace('_', ' ')} (${(m.confidence_score * 100).toFixed(0)}%)`;
                      const catStatus = c?.category_status ?? 'not_checked';
                      const unitStatus = c?.unit_status ?? 'not_checked';

                      return (
                        <tr key={m.farmer_row.excel_row} className="hover:bg-slate-50 align-top">
                          <td className="px-4 py-3 min-w-[240px]">
                            <div className="font-medium text-slate-900">{m.source_product}</div>
                            <div className="text-[11px] text-slate-500 mt-0.5">
                              {m.farmer_row.pack_size} {m.farmer_row.unit} · {m.farmer_row.product_category || 'No category'}
                            </div>
                            <div className="mt-1.5 flex items-center gap-1.5 text-xs">
                              <span className="text-slate-400">→</span>
                              {m.selected_catalogue_product ? (
                                <span className="text-slate-800 font-medium">
                                  {m.selected_catalogue_product.parent_product_name}
                                  {m.product_identifier && (
                                    <span className="ml-1.5 font-mono text-[11px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 border border-slate-200">
                                      {m.product_identifier}
                                    </span>
                                  )}
                                </span>
                              ) : (
                                <span className="text-slate-400 italic">No catalogue match</span>
                              )}
                            </div>
                          </td>

                          <td className="px-4 py-3 text-xs whitespace-nowrap">
                            <div className="flex items-center gap-1.5">
                              {nameStatus === 'passed' ? (
                                <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                              ) : nameStatus === 'review' ? (
                                <AlertTriangle className="w-4 h-4 text-amber-500 shrink-0" />
                              ) : (
                                <XCircle className="w-4 h-4 text-red-500 shrink-0" />
                              )}
                              <span
                                className={
                                  nameStatus === 'passed'
                                    ? 'font-medium text-emerald-800'
                                    : nameStatus === 'review'
                                      ? 'font-medium text-amber-800'
                                      : 'font-medium text-red-700'
                                }
                              >
                                {nameDetail}
                              </span>
                            </div>
                            <div className="text-[11px] text-slate-500 mt-0.5 pl-5.5 tabular-nums">
                              Score: {(m.confidence_score * 100).toFixed(0)}%
                            </div>
                          </td>

                          <td className="px-4 py-3 text-xs">
                            {catStatus === 'exact' || catStatus === 'grouped' ? (
                              <div>
                                <div className="flex items-center gap-1.5 text-emerald-800 font-medium">
                                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                                  <span>{catStatus === 'exact' ? 'Exact' : `Group: ${c?.category_group ?? 'matched'}`}</span>
                                </div>
                                {m.selected_catalogue_product && (
                                  <div className="text-[11px] text-slate-500 mt-0.5">
                                    {m.selected_catalogue_product.category}
                                  </div>
                                )}
                              </div>
                            ) : catStatus === 'failed' ? (
                              <div className="flex items-center gap-1.5 text-red-700 font-medium">
                                <XCircle className="w-4 h-4 text-red-500 shrink-0" />
                                <span>Mismatch</span>
                              </div>
                            ) : (
                              <div className="flex items-center gap-1.5 text-slate-400">
                                <Minus className="w-3.5 h-3.5 shrink-0" />
                                <span>{catStatus === 'skipped' ? 'Skipped' : 'Not checked'}</span>
                              </div>
                            )}
                          </td>

                          <td className="px-4 py-3 text-xs">
                            {unitStatus === 'exact' || unitStatus === 'converted' ? (
                              <div>
                                <div className="flex items-center gap-1.5 text-emerald-800 font-medium">
                                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                                  <span>{unitStatus === 'exact' ? 'Exact' : 'Converted'}</span>
                                </div>
                                {c?.unit_detail && (
                                  <div className="text-[11px] text-slate-500 mt-0.5">{c.unit_detail}</div>
                                )}
                              </div>
                            ) : unitStatus === 'fallback' ? (
                              <div>
                                <div className="flex items-center gap-1.5 text-amber-800 font-medium">
                                  <AlertTriangle className="w-4 h-4 text-amber-500 shrink-0" />
                                  <span>Fallback</span>
                                </div>
                                {c?.unit_detail && (
                                  <div className="text-[11px] text-amber-700 mt-0.5">{c.unit_detail}</div>
                                )}
                              </div>
                            ) : unitStatus === 'failed' ? (
                              <div>
                                <div className="flex items-center gap-1.5 text-red-700 font-medium">
                                  <XCircle className="w-4 h-4 text-red-500 shrink-0" />
                                  <span>Mismatch</span>
                                </div>
                                {c?.unit_detail && (
                                  <div className="text-[11px] text-red-600 mt-0.5 max-w-[180px]">{c.unit_detail}</div>
                                )}
                              </div>
                            ) : (
                              <div className="flex items-center gap-1.5 text-slate-400">
                                <Minus className="w-3.5 h-3.5 shrink-0" />
                                <span>{unitStatus === 'skipped' ? 'Skipped (Cat. failed)' : 'Not checked'}</span>
                              </div>
                            )}
                          </td>

                          <td className="px-4 py-3 whitespace-nowrap">
                            <StatusBadge
                              label={
                                m.review_status === 'auto_matched'
                                  ? 'Auto-Matched'
                                  : m.review_status === 'manual_review'
                                    ? 'Manual Review'
                                    : 'Unmatched'
                              }
                              tone={
                                m.review_status === 'auto_matched'
                                  ? 'success'
                                  : m.review_status === 'manual_review'
                                    ? 'warning'
                                    : 'error'
                              }
                            />
                          </td>

                          <td className="px-4 py-3 text-xs whitespace-nowrap">
                            {m.review_status === 'auto_matched' ? (
                              <div>
                                <span className="inline-flex items-center px-2 py-0.5 rounded-full font-medium bg-emerald-50 text-emerald-800 border border-emerald-200">
                                  +{m.farmer_row.count_of_pack} packs
                                </span>
                                {m.selected_catalogue_product && (
                                  <div className="text-[11px] text-slate-500 mt-0.5 tabular-nums">
                                    Stock: {m.selected_catalogue_product.stock} →{' '}
                                    {m.selected_catalogue_product.stock + m.farmer_row.count_of_pack}
                                  </div>
                                )}
                              </div>
                            ) : m.review_status === 'manual_review' ? (
                              <span className="inline-flex items-center px-2 py-0.5 rounded-full font-medium bg-amber-50 text-amber-800 border border-amber-200">
                                {c?.safety_status === 'tie'
                                  ? `Tie (${m.candidate_alternatives.length} candidates)`
                                  : c?.safety_status === 'duplicate_sku'
                                    ? 'Duplicate SKU'
                                    : unitStatus === 'fallback'
                                      ? 'Fallback Unit'
                                      : nameStatus === 'review'
                                        ? `Name ${(m.confidence_score * 100).toFixed(0)}%`
                                        : 'Needs Review'}
                              </span>
                            ) : (
                              <span className="text-slate-500">
                                {catStatus === 'failed'
                                  ? 'Blocked at Category'
                                  : unitStatus === 'failed'
                                    ? 'Blocked at Unit'
                                    : 'No Match'}
                              </span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      <RuleReviewModal
        open={reviewModalMode !== null}
        mode={reviewModalMode ?? 'preflight'}
        currentRules={currentRules}
        preflightData={preflightResult}
        aiAliasCandidates={(session?.matches ?? [])
          .filter((m) => m.match_method === 'ai_assisted' && m.selected_catalogue_product)
          .map((m) => ({
            canonical: m.selected_catalogue_product!.parent_product_name,
            alias: m.source_product,
            reason: m.reason,
          }))}
        onSavePreflight={handleApprovePreflightRules}
        onSaveAliases={handleSaveAiAliases}
        onClose={() => setReviewModalMode(null)}
      />
    </div>
  );
}
