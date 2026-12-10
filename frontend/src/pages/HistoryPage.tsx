import { useEffect, useState } from 'react';
import { History } from 'lucide-react';
import { StatusBadge } from '../components/common/StatusBadge';
import { api } from '../services/api';
import type { LedgerRunEntry } from '../types/sync';

export function HistoryPage() {
  const [runs, setRuns] = useState<LedgerRunEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getHistory()
      .then((res) => setRuns(res.runs))
      .catch((err) => setError(err instanceof Error ? err.message : 'Failed to load history.'))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900 tracking-tight">Sync History</h1>
        <p className="mt-1 text-sm text-slate-600">
          Audit ledger of all synchronization runs recorded for idempotency and traceability.
        </p>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-50 border border-red-200 text-sm text-red-800">
          {error}
        </div>
      )}

      <div className="bg-white border border-slate-200 rounded-xl shadow-xs overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200 flex items-center gap-2">
          <History className="w-4 h-4 text-[#1B4332]" />
          <h2 className="text-base font-semibold text-slate-900">Run Ledger ({runs.length})</h2>
        </div>

        {loading ? (
          <div className="p-8 text-center text-sm text-slate-500">Loading run history...</div>
        ) : runs.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">No sync runs recorded yet.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500 border-b border-slate-200">
                <tr>
                  <th className="px-4 py-3">Run ID</th>
                  <th className="px-4 py-3">Date & Time</th>
                  <th className="px-4 py-3">Catalogue File</th>
                  <th className="px-4 py-3">Farmer Extract</th>
                  <th className="px-4 py-3 text-right">Incoming</th>
                  <th className="px-4 py-3 text-right">Updated</th>
                  <th className="px-4 py-3 text-right">Review</th>
                  <th className="px-4 py-3 text-right">Unmatched</th>
                  <th className="px-4 py-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {runs.map((r) => (
                  <tr key={r.run_id} className="hover:bg-slate-50">
                    <td className="px-4 py-3 font-mono text-xs">{r.run_id}</td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      {new Date(r.timestamp).toLocaleString()}
                    </td>
                    <td className="px-4 py-3">{r.catalogue_file}</td>
                    <td className="px-4 py-3">{r.farmer_file}</td>
                    <td className="px-4 py-3 text-right tabular-nums">
                      {r.total_incoming_records ?? '—'}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums font-medium">
                      {r.updated_count}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums">
                      {r.manual_review_count ?? '—'}
                    </td>
                    <td className="px-4 py-3 text-right tabular-nums">
                      {r.unmatched_count ?? '—'}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge
                        label={r.status === 'completed' ? 'Completed' : r.status}
                        tone={r.status === 'completed' ? 'success' : 'info'}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
