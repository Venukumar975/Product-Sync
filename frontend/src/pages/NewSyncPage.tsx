import { useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Loader2,
  Play,
  Search,
  Sparkles,
} from 'lucide-react';
import { FileDropzone } from '../components/common/FileDropzone';
import { StatusBadge } from '../components/common/StatusBadge';
import { api } from '../services/api';
import type {
  CatalogueColumnMapping,
  FarmerColumnMapping,
  NavPage,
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
                      <th className="px-4 py-3">Incoming Product</th>
                      <th className="px-4 py-3">Pack</th>
                      <th className="px-4 py-3">Matched Catalogue Product</th>
                      <th className="px-4 py-3">SKU</th>
                      <th className="px-4 py-3">Method</th>
                      <th className="px-4 py-3 text-right">Score</th>
                      <th className="px-4 py-3">Status</th>
                      <th className="px-4 py-3">Decision Reason</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-200">
                    {filteredMatches.map((m) => (
                      <tr key={m.farmer_row.excel_row} className="hover:bg-slate-50">
                        <td className="px-4 py-3 font-medium text-slate-900">{m.source_product}</td>
                        <td className="px-4 py-3 text-xs text-slate-600">
                          {m.farmer_row.pack_size} {m.farmer_row.unit}
                        </td>
                        <td className="px-4 py-3 text-slate-800">
                          {m.selected_catalogue_product?.parent_product_name ?? '—'}
                        </td>
                        <td className="px-4 py-3 font-mono text-xs text-slate-700">
                          {m.product_identifier ?? '—'}
                        </td>
                        <td className="px-4 py-3 text-xs capitalize text-slate-600">
                          {m.match_method.replace('_', ' ')}
                        </td>
                        <td className="px-4 py-3 text-right tabular-nums text-xs">
                          {(m.confidence_score * 100).toFixed(0)}%
                        </td>
                        <td className="px-4 py-3">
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
                        <td className="px-4 py-3 text-xs text-slate-600 max-w-xs">{m.reason}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
