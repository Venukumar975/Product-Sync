import { useCallback, useEffect, useState } from 'react';
import { AppShell } from './components/layout/AppShell';
import { HistoryPage } from './pages/HistoryPage';
import { MatchReviewPage } from './pages/MatchReviewPage';
import { NewSyncPage } from './pages/NewSyncPage';
import { OverviewPage } from './pages/OverviewPage';
import { ReportsPage } from './pages/ReportsPage';
import { RulesPage } from './pages/RulesPage';
import { SettingsPage } from './pages/SettingsPage';
import { UpdatePreviewPage } from './pages/UpdatePreviewPage';
import { api } from './services/api';
import type { NavPage, OverviewResponse, SyncSessionState } from './types/sync';

export function App() {
  const [activePage, setActivePage] = useState<NavPage>('overview');
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [loadingOverview, setLoadingOverview] = useState(true);
  const [overviewError, setOverviewError] = useState<string | null>(null);
  const [aiConfigured, setAiConfigured] = useState(false);
  const [activeModel, setActiveModel] = useState<string | null>(null);
  const [session, setSession] = useState<SyncSessionState | null>(null);

  const refreshOverview = useCallback(async () => {
    setLoadingOverview(true);
    try {
      const [healthRes, overviewRes] = await Promise.all([
        api.getHealth(),
        api.getOverview(),
      ]);
      setAiConfigured(healthRes.ai_configured);
      setActiveModel(healthRes.active_model);
      setOverview(overviewRes);
      setOverviewError(null);
    } catch (err) {
      setOverviewError(err instanceof Error ? err.message : 'Failed to load overview.');
    } finally {
      setLoadingOverview(false);
    }
  }, []);

  useEffect(() => {
    refreshOverview();
  }, [refreshOverview]);

  return (
    <AppShell
      activePage={activePage}
      onNavigate={setActivePage}
      session={session}
      aiConfigured={aiConfigured}
      activeModel={activeModel}
    >
      {activePage === 'overview' && (
        <OverviewPage
          overview={overview}
          loading={loadingOverview}
          error={overviewError}
          onStartNewSync={() => setActivePage('new-sync')}
          onNavigate={setActivePage}
        />
      )}

      {activePage === 'new-sync' && (
        <NewSyncPage
          session={session}
          onSessionChange={setSession}
          aiConfigured={aiConfigured}
          onNavigate={setActivePage}
        />
      )}

      {activePage === 'match-review' && session && (
        <MatchReviewPage
          session={session}
          onSessionChange={setSession}
          onNavigate={setActivePage}
        />
      )}

      {activePage === 'update-preview' && session && (
        <UpdatePreviewPage
          session={session}
          onSessionChange={setSession}
          onCommitted={refreshOverview}
          onNavigate={setActivePage}
        />
      )}

      {activePage === 'reports' && session && (
        <ReportsPage session={session} onNavigate={setActivePage} />
      )}

      {activePage === 'rules' && (
        <RulesPage sessionApiCalls={session?.session_api_calls ?? null} />
      )}

      {activePage === 'history' && <HistoryPage />}

      {activePage === 'settings' && (
        <SettingsPage onAiStatusChange={refreshOverview} />
      )}
    </AppShell>
  );
}

export default App;
