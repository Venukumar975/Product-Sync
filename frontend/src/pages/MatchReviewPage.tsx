import { useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Check,
  ChevronDown,
  ChevronUp,
  HelpCircle,
  Sparkles,
  X,
} from 'lucide-react';
import { StatusBadge } from '../components/common/StatusBadge';
import { api } from '../services/api';
import type { NavPage, SyncSessionState } from '../types/sync';

interface MatchReviewPageProps {
  session: SyncSessionState;
  onSessionChange: (session: SyncSessionState) => void;
  onNavigate: (page: NavPage) => void;
}

export function MatchReviewPage({
  session,
  onSessionChange,
  onNavigate,
}: MatchReviewPageProps) {
  const [busyRow, setBusyRow] = useState<number | null>(null);
  const [expandedRow, setExpandedRow] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reviewItems = session.plan?.manual_review_records ?? [];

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
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900 tracking-tight">Match Review</h1>
          <p className="mt-1 text-sm text-slate-600">
            Inspect uncertain, unit-mismatched, or AI-suggested matches before applying updates.
          </p>
        </div>

        <button
          type="button"
          onClick={() => onNavigate('update-preview')}
          className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg text-sm font-medium text-white bg-[#1B4332] hover:opacity-95"
        >
          <span>Continue to Update Preview</span>
          <ArrowRight className="w-4 h-4" />
        </button>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-50 border border-red-200 text-sm text-red-800">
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
        <div className="space-y-4">
          {reviewItems.map((item) => {
            const rowNum = item.farmer_row.excel_row;
            const isBusy = busyRow === rowNum;
            const isExpanded = expandedRow === rowNum;
            const isAi = item.match_method === 'ai_assisted';

            return (
              <div
                key={rowNum}
                className="bg-white border border-slate-200 rounded-xl p-5 shadow-xs space-y-4"
              >
                <div className="flex flex-col lg:flex-row lg:items-start lg:justify-between gap-4">
                  <div className="space-y-2 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-mono text-slate-500">Row {rowNum}</span>
                      <h2 className="text-base font-semibold text-slate-900">
                        {item.source_product}
                      </h2>
                      <StatusBadge label="Manual Review Required" tone="warning" />
                      {isAi && (
                        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium bg-blue-50 text-blue-800 border border-blue-200">
                          <Sparkles className="w-3 h-3" />
                          AI Suggestion (Unverified)
                        </span>
                      )}
                    </div>

                    <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-600">
                      <span>
                        <strong>Category:</strong> {item.farmer_row.product_category || '—'}
                      </span>
                      <span>
                        <strong>Incoming Pack:</strong> {item.farmer_row.pack_size} {item.farmer_row.unit}
                      </span>
                      <span>
                        <strong>Count of Pack:</strong> {item.farmer_row.count_of_pack}
                      </span>
                      <span>
                        <strong>Price / MRP:</strong> ₹{item.farmer_row.sale_price} / ₹{item.farmer_row.mrp}
                      </span>
                    </div>

                    <div className="p-3 rounded-lg bg-amber-50/70 border border-amber-200 text-xs text-amber-900 flex items-start gap-2">
                      <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-700" />
                      <div>
                        <p className="font-medium">
                          Suggested Catalogue Match:{' '}
                          {item.selected_catalogue_product ? (
                            <span>
                              {item.selected_catalogue_product.parent_product_name} (SKU:{' '}
                              <span className="font-mono">{item.product_identifier}</span>,{' '}
                              {item.selected_catalogue_product.quantity}{' '}
                              {item.selected_catalogue_product.unit})
                            </span>
                          ) : (
                            'None'
                          )}
                        </p>
                        <p className="mt-1 text-amber-800">
                          <strong>Method:</strong> {item.match_method.replace('_', ' ')} |{' '}
                          <strong>Confidence:</strong> {(item.confidence_score * 100).toFixed(0)}%{' '}
                          — {item.reason}
                        </p>
                      </div>
                    </div>
                  </div>

                  <div className="flex flex-wrap lg:flex-col gap-2 shrink-0">
                    {item.selected_catalogue_product && (
                      <>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleAction(rowNum, 'approve')}
                          className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-medium text-white bg-emerald-700 hover:bg-emerald-800 disabled:opacity-50"
                        >
                          <Check className="w-3.5 h-3.5" />
                          <span>Approve Match</span>
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={async () => {
                            await api.addProductAlias(
                              item.selected_catalogue_product!.parent_product_name,
                              item.source_product,
                            );
                            await handleAction(rowNum, 'approve');
                          }}
                          className="inline-flex items-center justify-center gap-1.5 px-3.5 py-1.5 rounded-lg text-[11px] font-medium text-[#1B4332] bg-[#E9F5EE] hover:bg-[#D8F3DC] disabled:opacity-50"
                        >
                          <span>Approve &amp; Save Alias</span>
                        </button>
                      </>
                    )}
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => handleAction(rowNum, 'reject')}
                      className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-medium text-red-700 bg-red-50 border border-red-200 hover:bg-red-100 disabled:opacity-50"
                    >
                      <X className="w-3.5 h-3.5" />
                      <span>Reject Match</span>
                    </button>
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => handleAction(rowNum, 'mark_unmatched')}
                      className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-medium text-slate-700 bg-slate-100 hover:bg-slate-200 disabled:opacity-50"
                    >
                      <HelpCircle className="w-3.5 h-3.5" />
                      <span>Mark Unmatched</span>
                    </button>
                  </div>
                </div>

                {item.candidate_alternatives.length > 0 && (
                  <div className="pt-2 border-t border-slate-100">
                    <button
                      type="button"
                      onClick={() => setExpandedRow(isExpanded ? null : rowNum)}
                      className="inline-flex items-center gap-1.5 text-xs font-medium text-[#1B4332] hover:underline"
                    >
                      {isExpanded ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                      <span>
                        {isExpanded ? 'Hide' : 'Show'} Candidate Alternatives (
                        {item.candidate_alternatives.length})
                      </span>
                    </button>

                    {isExpanded && (
                      <div className="mt-3 overflow-x-auto border border-slate-200 rounded-lg">
                        <table className="w-full text-xs text-left">
                          <thead className="bg-slate-50 text-slate-600 border-b border-slate-200">
                            <tr>
                              <th className="px-3 py-2">SKU</th>
                              <th className="px-3 py-2">Catalogue Product</th>
                              <th className="px-3 py-2">Variant</th>
                              <th className="px-3 py-2">Pack</th>
                              <th className="px-3 py-2 text-right">Score</th>
                              <th className="px-3 py-2">Note</th>
                              <th className="px-3 py-2 text-right">Action</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-100">
                            {item.candidate_alternatives.map((alt) => (
                              <tr key={alt.item_code}>
                                <td className="px-3 py-2 font-mono">{alt.item_code}</td>
                                <td className="px-3 py-2 font-medium">{alt.parent_product_name}</td>
                                <td className="px-3 py-2">{alt.child_product_name || '—'}</td>
                                <td className="px-3 py-2">
                                  {alt.quantity} {alt.unit}
                                </td>
                                <td className="px-3 py-2 text-right tabular-nums">
                                  {(alt.score * 100).toFixed(0)}%
                                </td>
                                <td className="px-3 py-2 text-slate-500">{alt.compatibility_note}</td>
                                <td className="px-3 py-2 text-right">
                                  <button
                                    type="button"
                                    disabled={isBusy}
                                    onClick={() =>
                                      handleAction(rowNum, 'select_candidate', alt.item_code)
                                    }
                                    className="px-2.5 py-1 rounded bg-[#E9F5EE] text-[#1B4332] font-medium hover:bg-[#D8F3DC]"
                                  >
                                    Select
                                  </button>
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
