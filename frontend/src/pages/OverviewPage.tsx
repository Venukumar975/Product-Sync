import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Database,
  FileSpreadsheet,
  HelpCircle,
  PackageCheck,
} from 'lucide-react';
import { StatCard } from '../components/common/StatCard';
import { StatusBadge } from '../components/common/StatusBadge';
import type { NavPage, OverviewResponse } from '../types/sync';

interface OverviewPageProps {
  overview: OverviewResponse | null;
  loading: boolean;
  error: string | null;
  onStartNewSync: () => void;
  onNavigate: (page: NavPage) => void;
}

export function OverviewPage({
  overview,
  loading,
  error,
  onStartNewSync,
  onNavigate,
}: OverviewPageProps) {
  const latest = overview?.latest_run ?? null;

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900 tracking-tight">
            Operations Overview
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Synchronize your master product catalogue with incoming farmer delivery extracts.
          </p>
        </div>

        <button
          type="button"
          onClick={onStartNewSync}
          className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-lg text-sm font-medium text-white bg-gradient-to-r from-[#1B4332] to-[#2D6A4F] hover:opacity-95 shadow-xs focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-[#1B4332] transition-opacity"
        >
          <span>New Synchronization</span>
          <ArrowRight className="w-4 h-4" />
        </button>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-red-50 border border-red-200 text-sm text-red-800">
          {error}
        </div>
      )}

      {loading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
          {Array.from({ length: 5 }).map((_, i) => (
            <div key={i} className="h-28 rounded-xl bg-white border border-slate-200 animate-pulse" />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-4">
          <StatCard
            title="Catalogue Products"
            value={latest?.total_catalogue_products ?? '—'}
            subtitle={latest ? latest.catalogue_file : 'No catalogue synced yet'}
            icon={Database}
            tone="info"
          />
          <StatCard
            title="Latest Processed"
            value={latest?.total_incoming_records ?? '—'}
            subtitle={latest ? latest.farmer_file : 'Awaiting first run'}
            icon={FileSpreadsheet}
          />
          <StatCard
            title="Matched & Updated"
            value={latest?.updated_count ?? '—'}
            subtitle={latest ? `${latest.auto_matched_count ?? latest.updated_count} auto-matched` : undefined}
            icon={CheckCircle2}
            tone="success"
          />
          <StatCard
            title="Manual Review"
            value={latest?.manual_review_count ?? '—'}
            subtitle="Uncertain or unit-mismatch"
            icon={AlertTriangle}
            tone="warning"
          />
          <StatCard
            title="Unmatched"
            value={latest?.unmatched_count ?? '—'}
            subtitle="New or incompatible items"
            icon={HelpCircle}
            tone="error"
          />
        </div>
      )}

      <div className="bg-white border border-slate-200 rounded-xl shadow-xs overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-200 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <PackageCheck className="w-4 h-4 text-[#1B4332]" />
            <h2 className="text-base font-semibold text-slate-900">Recent Synchronization Runs</h2>
          </div>
          {overview && overview.total_runs > 0 && (
            <button
              type="button"
              onClick={() => onNavigate('history')}
              className="text-xs font-medium text-[#1B4332] hover:underline"
            >
              View all ({overview.total_runs})
            </button>
          )}
        </div>

        {!latest ? (
          <div className="p-10 text-center">
            <p className="text-sm font-medium text-slate-700">No synchronization runs recorded yet</p>
            <p className="mt-1 text-xs text-slate-500">
              Upload your Product Catalogue and Farmer Extract Excel workbooks to start your first sync.
            </p>
            <button
              type="button"
              onClick={onStartNewSync}
              className="mt-4 inline-flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-medium bg-[#E9F5EE] text-[#1B4332] hover:bg-[#D8F3DC]"
            >
              Start First Sync
            </button>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-slate-50 text-xs uppercase text-slate-500 border-b border-slate-200">
                <tr>
                  <th className="px-5 py-3 font-medium">Run ID</th>
                  <th className="px-5 py-3 font-medium">Timestamp</th>
                  <th className="px-5 py-3 font-medium">Catalogue</th>
                  <th className="px-5 py-3 font-medium">Farmer Extract</th>
                  <th className="px-5 py-3 font-medium text-right">Updated SKUs</th>
                  <th className="px-5 py-3 font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {overview?.recent_runs.map((run) => (
                  <tr key={run.run_id} className="hover:bg-slate-50">
                    <td className="px-5 py-3 font-mono text-xs text-slate-700">{run.run_id}</td>
                    <td className="px-5 py-3 text-slate-600 text-xs">
                      {new Date(run.timestamp).toLocaleString()}
                    </td>
                    <td className="px-5 py-3 text-slate-800">{run.catalogue_file}</td>
                    <td className="px-5 py-3 text-slate-800">{run.farmer_file}</td>
                    <td className="px-5 py-3 text-right font-medium tabular-nums">
                      {run.updated_count}
                    </td>
                    <td className="px-5 py-3">
                      <StatusBadge
                        label={run.status === 'completed' ? 'Completed' : run.status}
                        tone={run.status === 'completed' ? 'success' : 'info'}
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
