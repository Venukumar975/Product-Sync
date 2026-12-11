import {
  BookOpen,
  CheckSquare,
  ChevronLeft,
  ChevronRight,
  FileSpreadsheet,
  GitCompare,
  History,
  LayoutDashboard,
  RefreshCw,
  Settings,
} from 'lucide-react';
import type { NavPage } from '../../types/sync';

interface SidebarProps {
  activePage: NavPage;
  onNavigate: (page: NavPage) => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
  reviewCount?: number;
  hasSession?: boolean;
}

const NAV_ITEMS: {
  id: NavPage;
  label: string;
  icon: typeof LayoutDashboard;
  requiresSession?: boolean;
}[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'new-sync', label: 'New Sync', icon: RefreshCw },
  { id: 'match-review', label: 'Match Review', icon: CheckSquare, requiresSession: true },
  { id: 'update-preview', label: 'Update Preview', icon: GitCompare, requiresSession: true },
  { id: 'reports', label: 'Reports', icon: FileSpreadsheet, requiresSession: true },
  { id: 'rules', label: 'Rules & JSONs', icon: BookOpen },
  { id: 'history', label: 'Sync History', icon: History },
  { id: 'settings', label: 'Settings', icon: Settings },
];

export function Sidebar({
  activePage,
  onNavigate,
  collapsed,
  onToggleCollapse,
  reviewCount = 0,
  hasSession = false,
}: SidebarProps) {
  return (
    <aside
      className={`bg-white border-r border-slate-300 flex flex-col shrink-0 transition-all duration-200 ${
        collapsed ? 'w-16' : 'w-60'
      }`}
      aria-label="Primary Navigation"
    >
      <div className="h-16 px-4 border-b border-slate-300 flex items-center justify-between">
        {!collapsed && (
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-[#1B4332] text-white flex items-center justify-center font-semibold text-sm">
              PS
            </div>
            <div>
              <p className="text-sm font-semibold text-slate-900 leading-tight">Product Sync</p>
              <p className="text-[11px] text-slate-500">Catalogue Ops</p>
            </div>
          </div>
        )}
        <button
          type="button"
          onClick={onToggleCollapse}
          className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100 hover:text-slate-800 focus:outline-none focus:ring-2 focus:ring-[#1B4332]"
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
        </button>
      </div>

      <nav className="flex-1 p-2.5 space-y-1">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = activePage === item.id;
          const disabled = Boolean(item.requiresSession && !hasSession);
          return (
            <button
              key={item.id}
              type="button"
              disabled={disabled}
              onClick={() => onNavigate(item.id)}
              title={
                disabled
                  ? 'Start a sync session first'
                  : collapsed
                    ? item.label
                    : undefined
              }
              className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm font-medium transition-colors focus:outline-none focus:ring-2 focus:ring-[#1B4332] ${
                active
                  ? 'bg-[#E9F5EE] text-[#1B4332]'
                  : disabled
                    ? 'text-slate-300 cursor-not-allowed'
                    : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
              }`}
            >
              <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
              {!collapsed && <span className="flex-1 text-left">{item.label}</span>}
              {!collapsed && item.id === 'match-review' && reviewCount > 0 && (
                <span className="px-2 py-0.5 text-xs font-semibold rounded-full bg-amber-100 text-amber-800">
                  {reviewCount}
                </span>
              )}
            </button>
          );
        })}
      </nav>
    </aside>
  );
}
