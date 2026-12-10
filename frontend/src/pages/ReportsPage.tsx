import { CheckCircle2, Download, FileSpreadsheet, Info } from 'lucide-react';
import { StatCard } from '../components/common/StatCard';
import { StatusBadge } from '../components/common/StatusBadge';
import { api } from '../services/api';
import type { NavPage, SyncSessionState } from '../types/sync';

interface ReportsPageProps {
  session: SyncSessionState;
  onNavigate: (page: NavPage) => void;
}

export function ReportsPage({ session, onNavigate }: ReportsPageProps) {
  const exec = session.execution;
  const plan = session.plan;

  if (!exec) {
    return (
      <div className="bg-white border border-slate-200 rounded-xl p-10 text-center space-y-3">
        <p className="text-base font-semibold text-slate-900">No outputs generated yet</p>
        <p className="text-sm text-slate-500">
          Review your proposed updates and commit them to generate downloadable Excel and CSV reports.
        </p>
        <button
          type="button"
          onClick={() => onNavigate('update-preview')}
          className="px-4 py-2 rounded-lg text-sm font-medium text-white bg-[#1B4332]"
        >
          Go to Update Preview
        </button>
      </div>
    );
  }

  const artifacts: {
    key: 'updated_catalogue' | 'reconciliation_report' | 'manual_review_csv' | 'unmatched_csv';
    title: string;
    description: string;
    format: string;
    disabled?: boolean;
  }[] = [
    {
      key: 'updated_catalogue',
      title: 'Updated Product Catalogue',
      description: 'Master catalogue copy with approved Sale Price, MRP, and Stock updates.',
      format: 'XLSX',
      disabled: exec.status === 'skipped_duplicate',
    },
    {
      key: 'reconciliation_report',
      title: 'Reconciliation Report',
      description: '6-sheet audit workbook covering all matched, AI, review, unmatched, and invalid rows.',
      format: 'XLSX',
    },
    {
      key: 'manual_review_csv',
      title: 'Manual Review Report',
      description: 'CSV export of uncertain matches requiring operator sign-off.',
      format: 'CSV',
    },
    {
      key: 'unmatched_csv',
      title: 'Unmatched Products Report',
      description: 'CSV export of incoming products with no compatible catalogue SKU.',
      format: 'CSV',
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900 tracking-tight">
            Reports & Downloads
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Run ID <span className="font-mono">{exec.run_id}</span> — {exec.message}
          </p>
        </div>
        <StatusBadge
          label={exec.status === 'completed' ? 'Sync Completed' : 'Duplicate Run Skipped'}
          tone={exec.status === 'completed' ? 'success' : 'info'}
        />
      </div>

      {exec.status === 'skipped_duplicate' && (
        <div className="p-4 rounded-xl bg-blue-50 border border-blue-200 text-sm text-blue-900 flex items-start gap-2.5">
          <Info className="w-5 h-5 text-blue-700 shrink-0 mt-0.5" />
          <div>
            <p className="font-medium">Idempotency Guard Triggered</p>
            <p className="text-xs mt-0.5 text-blue-800">{exec.message}</p>
          </div>
        </div>
      )}

      <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
        <StatCard
          title="Updated SKUs"
          value={exec.updated_count}
          icon={CheckCircle2}
          tone="success"
        />
        <StatCard
          title="Manual Review"
          value={plan?.manual_review_records.length ?? 0}
          icon={FileSpreadsheet}
          tone="warning"
        />
        <StatCard
          title="Unmatched"
          value={plan?.unmatched_records.length ?? 0}
          icon={FileSpreadsheet}
          tone="error"
        />
        <StatCard
          title="Invalid / Conflict"
          value={plan?.invalid_records.length ?? 0}
          icon={FileSpreadsheet}
        />
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {artifacts.map((art) => (
          <div
            key={art.key}
            className="bg-white border border-slate-200 rounded-xl p-5 flex items-center justify-between gap-4"
          >
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-semibold text-slate-900">{art.title}</h2>
                <span className="px-2 py-0.5 text-[10px] font-semibold rounded bg-slate-100 text-slate-600">
                  {art.format}
                </span>
              </div>
              <p className="mt-1 text-xs text-slate-500">{art.description}</p>
            </div>

            {art.disabled ? (
              <span className="text-xs text-slate-400 shrink-0">Skipped</span>
            ) : (
              <a
                href={api.getDownloadUrl(session.session_id, art.key)}
                download
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-medium bg-[#E9F5EE] text-[#1B4332] hover:bg-[#D8F3DC] shrink-0"
              >
                <Download className="w-3.5 h-3.5" />
                <span>Download</span>
              </a>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
