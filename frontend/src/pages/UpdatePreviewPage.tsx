import { useState } from 'react';
import { ArrowRight, CheckCircle2, ShieldAlert } from 'lucide-react';
import { ConfirmDialog } from '../components/common/ConfirmDialog';
import { StatusBadge } from '../components/common/StatusBadge';
import { api } from '../services/api';
import type { NavPage, SyncSessionState } from '../types/sync';

interface UpdatePreviewPageProps {
  session: SyncSessionState;
  onSessionChange: (session: SyncSessionState) => void;
  onCommitted: () => void;
  onNavigate: (page: NavPage) => void;
}

export function UpdatePreviewPage({
  session,
  onSessionChange,
  onCommitted,
  onNavigate,
}: UpdatePreviewPageProps) {
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [forceRun, setForceRun] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const plan = session.plan;
  const updates = plan?.proposed_updates ?? [];
  const pendingReviewCount = plan?.manual_review_records.length ?? 0;

  const handleCommit = async () => {
    setCommitting(true);
    setError(null);
    try {
      const updated = await api.commitUpdates(session.session_id, forceRun);
      onSessionChange(updated);
      setConfirmOpen(false);
      onCommitted();
      onNavigate('reports');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to commit updates.');
    } finally {
      setCommitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900 tracking-tight">
            Product Update Preview
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Review exact before-and-after Sale Price, MRP, and Stock changes before generating the updated catalogue.
          </p>
        </div>

        <button
          type="button"
          onClick={() => setConfirmOpen(true)}
          className="inline-flex items-center gap-2 px-5 py-2.5 rounded-lg text-sm font-medium text-white bg-gradient-to-r from-[#1B4332] to-[#2D6A4F] hover:opacity-95"
        >
          <CheckCircle2 className="w-4 h-4" />
          <span>Commit & Generate Outputs</span>
        </button>
      </div>

      {pendingReviewCount > 0 && (
        <div className="p-4 rounded-xl bg-amber-50 border border-amber-200 text-sm text-amber-900 flex items-center justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <ShieldAlert className="w-5 h-5 text-amber-700 shrink-0" />
            <span>
              <strong>{pendingReviewCount}</strong> record(s) still require manual review and will{' '}
              <strong>remain unchanged</strong> in the catalogue if you commit now.
            </span>
          </div>
          <button
            type="button"
            onClick={() => onNavigate('match-review')}
            className="px-3 py-1.5 rounded-lg text-xs font-medium bg-amber-200/70 text-amber-950 hover:bg-amber-200 shrink-0"
          >
            Review Now
          </button>
        </div>
      )}

      {error && (
        <div className="p-4 rounded-xl bg-red-50 border border-red-200 text-sm text-red-800">
          {error}
        </div>
      )}

      <div className="bg-white border border-slate-200 rounded-xl shadow-xs overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
          <h2 className="text-base font-semibold text-slate-900">
            Proposed Catalogue Updates ({updates.length} SKU{updates.length === 1 ? '' : 's'})
          </h2>
          <label className="flex items-center gap-2 text-xs text-slate-600 cursor-pointer">
            <input
              type="checkbox"
              checked={forceRun}
              onChange={(e) => setForceRun(e.target.checked)}
              className="rounded border-slate-300 text-[#1B4332]"
            />
            <span>Force re-apply if duplicate input files were already synced</span>
          </label>
        </div>

        {updates.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No approved updates to apply. Committing will still generate the reconciliation report.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500 border-b border-slate-200">
                <tr>
                  <th className="px-4 py-3">SKU</th>
                  <th className="px-4 py-3">Catalogue Product</th>
                  <th className="px-4 py-3">Method</th>
                  <th className="px-4 py-3 text-right">Sale Price</th>
                  <th className="px-4 py-3 text-right">MRP</th>
                  <th className="px-4 py-3 text-right">Stock (Packs)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {updates.map((u) => (
                  <tr key={u.item_code} className="hover:bg-slate-50">
                    <td className="px-4 py-3 font-mono text-xs text-slate-700">{u.item_code}</td>
                    <td className="px-4 py-3">
                      <p className="font-medium text-slate-900">{u.product_name}</p>
                      {u.child_product_name && (
                        <p className="text-xs text-slate-500">{u.child_product_name}</p>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge label={u.match_method.replace('_', ' ')} tone="success" />
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums">
                      <span className="text-slate-400">₹{u.old_sale_price}</span>
                      <ArrowRight className="w-3 h-3 inline mx-1.5 text-slate-400" />
                      <span className="font-semibold text-slate-900">₹{u.new_sale_price}</span>
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums">
                      <span className="text-slate-400">₹{u.old_mrp}</span>
                      <ArrowRight className="w-3 h-3 inline mx-1.5 text-slate-400" />
                      <span className="font-semibold text-slate-900">₹{u.new_mrp}</span>
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums">
                      <span className="text-slate-400">{u.old_stock}</span>
                      <span className="text-emerald-700 font-medium mx-1">
                        (+{u.stock_increment})
                      </span>
                      <ArrowRight className="w-3 h-3 inline mx-1 text-slate-400" />
                      <span className="font-semibold text-emerald-800">{u.new_stock}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title="Confirm Catalogue Synchronization"
        description={`This will create a new updated Excel catalogue with ${updates.length} updated SKU(s) and generate the 6-tab reconciliation report. The original catalogue file will remain untouched.`}
        confirmLabel="Apply Updates & Generate Reports"
        loading={committing}
        onConfirm={handleCommit}
        onCancel={() => setConfirmOpen(false)}
      />
    </div>
  );
}
