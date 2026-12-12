import { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Check,
  CheckCircle2,
  HelpCircle,
  Search,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { StatusBadge } from '../components/common/StatusBadge';
import { api } from '../services/api';
import type { MatchResult, NavPage, SyncSessionState } from '../types/sync';

interface MatchReviewPageProps {
  session: SyncSessionState;
  onSessionChange: (session: SyncSessionState) => void;
  onNavigate: (page: NavPage) => void;
}

function getGateLabel(item: MatchResult): string {
  const c = item.checks;
  if (c?.safety_status === 'tie') {
    return `Tie (${item.candidate_alternatives.length})`;
  }
  if (c?.safety_status === 'duplicate_sku') {
    return 'Duplicate SKU';
  }
  if (c?.unit_status === 'fallback') {
    return 'Fallback Unit';
  }
  if (item.match_method === 'ai_assisted') {
    return `AI ${(item.confidence_score * 100).toFixed(0)}%`;
  }
  return `Name ${(item.confidence_score * 100).toFixed(0)}%`;
}

export function MatchReviewPage({
  session,
  onSessionChange,
  onNavigate,
}: MatchReviewPageProps) {
  const [busyRow, setBusyRow] = useState<number | null>(null);
  const [selectedRow, setSelectedRow] = useState<number | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [error, setError] = useState<string | null>(null);

  const reviewItems = useMemo(
    () => session.plan?.manual_review_records ?? [],
    [session.plan?.manual_review_records],
  );

  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return reviewItems;
    return reviewItems.filter((item) => {
      const hay = `${item.source_product} ${item.product_identifier ?? ''} ${
        item.selected_catalogue_product?.parent_product_name ?? ''
      }`.toLowerCase();
      return hay.includes(q);
    });
  }, [reviewItems, searchQuery]);

  // Keep active selection valid as items are resolved
  useEffect(() => {
    if (filteredItems.length === 0) {
      setSelectedRow(null);
      return;
    }
    if (!filteredItems.some((item) => item.farmer_row.excel_row === selectedRow)) {
      setSelectedRow(filteredItems[0].farmer_row.excel_row);
    }
  }, [filteredItems, selectedRow]);

  const activeItem =
    filteredItems.find((item) => item.farmer_row.excel_row === selectedRow) ??
    filteredItems[0] ??
    null;

  const handleAction = async (
    farmerExcelRow: number,
    action: 'approve' | 'reject' | 'select_candidate' | 'mark_unmatched',
    selectedItemCode?: string,
  ) => {
    setBusyRow(farmerExcelRow);
    setError(null);
    try {
      const updated = await api.submitReview(session.session_id, {
        farmer_excel_row: farmerExcelRow,
        action,
        selected_item_code: selectedItemCode,
      });
      onSessionChange(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to submit review action.');
    } finally {
      setBusyRow(null);
    }
  };

  return (
    <div className="space-y-4">
      {/* Slim Top Action Bar */}
      <div className="bg-white border border-slate-200 rounded-xl px-4 py-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 shadow-2xs">
        <div className="flex flex-wrap items-center gap-3 flex-1">
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-amber-100 text-amber-950 border border-amber-300">
            Pending Review: {reviewItems.length}
          </span>
          {reviewItems.length > 0 && (
            <div className="relative flex-1 max-w-xs">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Filter review queue..."
                aria-label="Filter manual review queue"
                className="w-full pl-8 pr-3 py-1.5 text-xs border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#1B4332]"
              />
            </div>
          )}
        </div>

        <button
          type="button"
          onClick={() => onNavigate('update-preview')}
          className="inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg text-xs font-medium text-white bg-gradient-to-r from-[#1B4332] to-[#2D6A4F] hover:opacity-95 shadow-2xs shrink-0"
        >
          <span>Continue to Update Preview</span>
          <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-red-50 border border-red-200 text-xs text-red-800">
          {error}
        </div>
      )}

      {reviewItems.length === 0 ? (
        <div className="bg-white border border-slate-200 rounded-xl p-10 text-center">
          <p className="text-base font-semibold text-slate-900">All manual review items resolved</p>
          <p className="mt-1 text-sm text-slate-500">
            There are no pending uncertain matches. Proceed to Update Preview to inspect and commit changes.
          </p>
          <button
            type="button"
            onClick={() => onNavigate('update-preview')}
            className="mt-4 inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium text-white bg-[#1B4332]"
          >
            <span>Go to Update Preview</span>
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          {/* Left Queue Pane */}
          <div className="lg:col-span-4 bg-white border border-slate-200 rounded-xl shadow-2xs overflow-hidden">
            <div className="px-3.5 py-2.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between text-xs">
              <span className="font-semibold text-slate-700">Review Queue</span>
              <span className="text-slate-500 tabular-nums">{filteredItems.length} item(s)</span>
            </div>
            <div className="max-h-[68vh] overflow-y-auto divide-y divide-slate-100">
              {filteredItems.length === 0 ? (
                <p className="p-4 text-xs text-slate-500 text-center">
                  No review items match "{searchQuery}".
                </p>
              ) : (
                filteredItems.map((item) => {
                  const rNum = item.farmer_row.excel_row;
                  const active = activeItem?.farmer_row.excel_row === rNum;
                  return (
                    <button
                      key={rNum}
                      type="button"
                      onClick={() => setSelectedRow(rNum)}
                      className={`w-full text-left px-3.5 py-3 transition-colors border-l-4 ${
                        active
                          ? 'bg-[#E9F5EE]/60 border-l-[#1B4332]'
                          : 'bg-white border-l-transparent hover:bg-slate-50'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <p className="text-xs font-semibold text-slate-900 leading-snug">
                          {item.source_product}
                        </p>
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-100 text-amber-900 border border-amber-200 shrink-0">
                          {getGateLabel(item)}
                        </span>
                      </div>
                      <div className="mt-1 flex items-center justify-between text-[11px] text-slate-500">
                        <span>
                          Row {rNum} · {item.farmer_row.pack_size} {item.farmer_row.unit}
                        </span>
                        <span className="truncate max-w-[140px]">
                          {item.farmer_row.product_category || '—'}
                        </span>
                      </div>
                    </button>
                  );
                })
              )}
            </div>
          </div>

          {/* Right Detail Workspace */}
          {activeItem && (
            <div className="lg:col-span-8 bg-white border border-slate-200 rounded-xl shadow-2xs p-5 space-y-4">
              {/* Side-by-Side Comparison */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                      Incoming Farmer Row #{activeItem.farmer_row.excel_row}
                    </span>
                    <StatusBadge label="Incoming" tone="info" />
                  </div>
                  <p className="text-sm font-semibold text-slate-900">{activeItem.source_product}</p>
                  <div className="grid grid-cols-2 gap-y-1 text-xs text-slate-600 pt-1">
                    <span>
                      Category: <strong className="text-slate-800">{activeItem.farmer_row.product_category || '—'}</strong>
                    </span>
                    <span>
                      Pack: <strong className="text-slate-800">{activeItem.farmer_row.pack_size} {activeItem.farmer_row.unit}</strong>
                    </span>
                    <span>
                      Count: <strong className="text-slate-800">{activeItem.farmer_row.count_of_pack} packs</strong>
                    </span>
                    <span>
                      Sale / MRP: <strong className="text-slate-800">₹{activeItem.farmer_row.sale_price} / ₹{activeItem.farmer_row.mrp}</strong>
                    </span>
                  </div>
                </div>

                <div className="p-4 rounded-xl bg-amber-50/40 border border-amber-200 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-amber-900">
                      Top Suggested Catalogue Match
                    </span>
                    {activeItem.match_method === 'ai_assisted' ? (
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-blue-50 text-blue-800 border border-blue-200">
                        <Sparkles className="w-3 h-3" />
                        AI Suggestion
                      </span>
                    ) : (
                      <StatusBadge label={getGateLabel(activeItem)} tone="warning" />
                    )}
                  </div>
                  {activeItem.selected_catalogue_product ? (
                    <>
                      <p className="text-sm font-semibold text-slate-900">
                        {activeItem.selected_catalogue_product.parent_product_name}
                      </p>
                      <div className="grid grid-cols-2 gap-y-1 text-xs text-slate-600 pt-1">
                        <span>
                          SKU:{' '}
                          <strong className="font-mono text-slate-800">
                            {activeItem.product_identifier}
                          </strong>
                        </span>
                        <span>
                          Pack:{' '}
                          <strong className="text-slate-800">
                            {activeItem.selected_catalogue_product.quantity}{' '}
                            {activeItem.selected_catalogue_product.unit}
                          </strong>
                        </span>
                        <span>
                          Category:{' '}
                          <strong className="text-slate-800">
                            {activeItem.selected_catalogue_product.category || '—'}
                          </strong>
                        </span>
                        <span>
                          Stock:{' '}
                          <strong className="text-slate-800 tabular-nums">
                            {activeItem.selected_catalogue_product.stock}
                          </strong>
                        </span>
                      </div>
                      {activeItem.selected_catalogue_product.child_product_name && (
                        <p className="text-[11px] text-slate-500">
                          Variant: {activeItem.selected_catalogue_product.child_product_name}
                        </p>
                      )}
                    </>
                  ) : (
                    <p className="text-sm text-slate-500 italic">No primary suggestion</p>
                  )}
                </div>
              </div>

              {/* Structured Gate & Check Strip */}
              <div className="px-3.5 py-2.5 rounded-lg bg-slate-50 border border-slate-200 flex flex-wrap items-center gap-x-5 gap-y-1.5 text-xs">
                <span className="inline-flex items-center gap-1.5 text-slate-700">
                  {activeItem.checks?.name_status === 'passed' ? (
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                  ) : (
                    <AlertTriangle className="w-3.5 h-3.5 text-amber-500" />
                  )}
                  <span>
                    Name: <strong>{activeItem.checks?.name_method_detail ?? activeItem.match_method}</strong> (
                    {(activeItem.confidence_score * 100).toFixed(0)}%)
                  </span>
                </span>
                <span className="inline-flex items-center gap-1.5 text-slate-700">
                  {activeItem.checks?.category_status === 'failed' ? (
                    <XCircle className="w-3.5 h-3.5 text-red-500" />
                  ) : (
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                  )}
                  <span>
                    Category:{' '}
                    <strong>
                      {activeItem.checks?.category_group
                        ? `Group: ${activeItem.checks.category_group}`
                        : activeItem.checks?.category_status ?? 'checked'}
                    </strong>
                  </span>
                </span>
                <span className="inline-flex items-center gap-1.5 text-slate-700">
                  {activeItem.checks?.unit_status === 'fallback' ? (
                    <AlertTriangle className="w-3.5 h-3.5 text-amber-500" />
                  ) : activeItem.checks?.unit_status === 'failed' ? (
                    <XCircle className="w-3.5 h-3.5 text-red-500" />
                  ) : (
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                  )}
                  <span>
                    Unit: <strong>{activeItem.checks?.unit_detail || activeItem.checks?.unit_status || 'checked'}</strong>
                  </span>
                </span>
                <span className="text-[11px] text-slate-500">{activeItem.reason}</span>
              </div>

              {/* Candidate Alternatives — Always Visible */}
              {activeItem.candidate_alternatives.length > 0 && (
                <div className="space-y-2">
                  <p className="text-xs font-semibold text-slate-700">
                    Candidate Alternatives ({activeItem.candidate_alternatives.length}) — click Select to choose
                  </p>
                  <div className="max-h-52 overflow-y-auto border border-slate-200 rounded-lg">
                    <table className="w-full text-xs text-left">
                      <thead className="sticky top-0 z-10 bg-slate-50 text-slate-600 border-b border-slate-200">
                        <tr>
                          <th className="px-3 py-2">SKU</th>
                          <th className="px-3 py-2">Catalogue Product</th>
                          <th className="px-3 py-2">Variant</th>
                          <th className="px-3 py-2">Pack</th>
                          <th className="px-3 py-2 text-right">Score</th>
                          <th className="px-3 py-2 text-right">Action</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {activeItem.candidate_alternatives.map((alt) => {
                          const isTop = alt.item_code === activeItem.product_identifier;
                          return (
                            <tr key={alt.item_code} className={isTop ? 'bg-amber-50/40' : 'hover:bg-slate-50'}>
                              <td className="px-3 py-2 font-mono text-[11px]">{alt.item_code}</td>
                              <td className="px-3 py-2 font-medium text-slate-900">
                                {alt.parent_product_name}
                              </td>
                              <td className="px-3 py-2 text-slate-500">{alt.child_product_name || '—'}</td>
                              <td className="px-3 py-2 whitespace-nowrap">
                                {alt.quantity} {alt.unit}
                              </td>
                              <td className="px-3 py-2 text-right tabular-nums">
                                {(alt.score * 100).toFixed(0)}%
                              </td>
                              <td className="px-3 py-2 text-right">
                                <button
                                  type="button"
                                  disabled={busyRow === activeItem.farmer_row.excel_row}
                                  onClick={() =>
                                    handleAction(
                                      activeItem.farmer_row.excel_row,
                                      'select_candidate',
                                      alt.item_code,
                                    )
                                  }
                                  className="px-2.5 py-1 rounded bg-[#1B4332] text-white font-medium hover:opacity-90 disabled:opacity-50"
                                >
                                  Select
                                </button>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* Clean 3-Button Action Footer */}
              <div className="pt-2 border-t border-slate-200 flex flex-wrap items-center justify-end gap-2.5">
                <button
                  type="button"
                  disabled={busyRow === activeItem.farmer_row.excel_row}
                  onClick={() => handleAction(activeItem.farmer_row.excel_row, 'mark_unmatched')}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-medium text-red-700 bg-red-50 border border-red-200 hover:bg-red-100 disabled:opacity-50"
                >
                  <HelpCircle className="w-3.5 h-3.5" />
                  <span>Mark Unmatched</span>
                </button>

                {activeItem.selected_catalogue_product && (
                  <>
                    <button
                      type="button"
                      disabled={busyRow === activeItem.farmer_row.excel_row}
                      onClick={async () => {
                        await api.addProductAlias(
                          activeItem.selected_catalogue_product!.parent_product_name,
                          activeItem.source_product,
                        );
                        await handleAction(activeItem.farmer_row.excel_row, 'approve');
                      }}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-medium text-[#1B4332] bg-[#E9F5EE] border border-emerald-200 hover:bg-[#D8F3DC] disabled:opacity-50"
                    >
                      <span>Approve &amp; Save Alias</span>
                    </button>

                    <button
                      type="button"
                      disabled={busyRow === activeItem.farmer_row.excel_row}
                      onClick={() => handleAction(activeItem.farmer_row.excel_row, 'approve')}
                      className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-semibold text-white bg-emerald-700 hover:bg-emerald-800 disabled:opacity-50"
                    >
                      <Check className="w-3.5 h-3.5" />
                      <span>Approve Match</span>
                    </button>
                  </>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
