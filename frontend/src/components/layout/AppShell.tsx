import { useState, type ReactNode } from 'react';
import type { NavPage, SyncSessionState } from '../../types/sync';
import { Sidebar } from './Sidebar';

interface AppShellProps {
  activePage: NavPage;
  onNavigate: (page: NavPage) => void;
  session: SyncSessionState | null;
  aiConfigured: boolean;
  activeModel: string | null;
  children: ReactNode;
}

export function AppShell({
  activePage,
  onNavigate,
  session,
  aiConfigured,
  activeModel,
  children,
}: AppShellProps) {
  const [collapsed, setCollapsed] = useState(false);
  const reviewCount = session?.plan?.manual_review_records.length ?? 0;

  return (
    <div className="min-h-screen flex bg-[#EEF2F6] text-slate-900">
      <Sidebar
        activePage={activePage}
        onNavigate={onNavigate}
        collapsed={collapsed}
        onToggleCollapse={() => setCollapsed((c) => !c)}
        reviewCount={reviewCount}
        hasSession={Boolean(session)}
      />

      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-16 bg-white border-b border-slate-300 px-6 flex items-center justify-between gap-4 shadow-2xs">
          <div className="flex items-center gap-3 min-w-0">
            {session ? (
              <div className="flex items-center gap-2 text-xs text-slate-600 truncate">
                <span className="font-medium text-slate-800">Active Session:</span>
                <span className="px-2 py-0.5 bg-slate-100 rounded border border-slate-200 truncate">
                  {session.catalogue_filename}
                </span>
                <span>+</span>
                <span className="px-2 py-0.5 bg-slate-100 rounded border border-slate-200 truncate">
                  {session.farmer_filename}
                </span>
              </div>
            ) : (
              <p className="text-xs text-slate-500">
                No active sync session — start a new synchronization or inspect run history.
              </p>
            )}
          </div>

          <div className="flex items-center gap-3 shrink-0">
            <span
              className={`inline-flex items-center gap-1.5 text-xs px-2.5 py-1 rounded-full border ${
                aiConfigured
                  ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                  : 'bg-slate-100 text-slate-600 border-slate-200'
              }`}
            >
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  aiConfigured ? 'bg-emerald-600' : 'bg-slate-400'
                }`}
              />
              {aiConfigured
                ? `AI: ${activeModel && activeModel !== 'auto' ? activeModel : 'Auto Discovery'}`
                : 'Deterministic Mode'}
            </span>
          </div>
        </header>

        <main className="flex-1 p-6 max-w-7xl w-full mx-auto">{children}</main>
      </div>
    </div>
  );
}
