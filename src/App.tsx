import { AlertCircle, Menu, Moon, OctagonX, Pause, Play, PlugZap, Sun } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { send, useStudio } from './api';
import { AgentsView } from './components/AgentsView';
import { ApprovalStack } from './components/ApprovalStack';
import { GroupChatView } from './components/GroupChatView';
import { HistoryView } from './components/HistoryView';
import { SafetyView } from './components/SafetyView';
import { ScheduleView } from './components/ScheduleView';
import { Sidebar } from './components/Sidebar';
import { Team } from './components/Buddy';
import { FinishedToasts } from './components/FinishedToasts';
import { Oops } from './components/Oops';
import { StudioView } from './components/StudioView';
import { SystemView } from './components/SystemView';
import { UpdateNews } from './components/UpdateCard';
import { keep, useKept } from './kept';
import { Button } from './components/ui';
import { isActive } from './labels';
import { useLook } from './looks';
import { useSpokenNews } from './voice';
import type { AgentTask, Approval, NavSection } from './types';

const NONE: never[] = [];

const TITLES: Record<NavSection, string> = {
  studio: 'Home',
  chat: 'Chat',
  agents: 'My agents',
  schedule: 'Scheduled tasks',
  history: 'History',
  safety: 'Settings',
  system: 'Help and status',
};

export default function App() {
  const { state: whole, connection, error, clearError, run } = useStudio();
  const state = useMemo(() => whole && {
    ...whole,
    agents: whole.agents.filter((a) => a.added !== false),
    starters: whole.agents.filter((a) => a.added === false),
  }, [whole]);
  const [kept, setSection] = useKept('page', 'studio');
  const section = (kept in TITLES ? kept : 'studio') as NavSection;
  useEffect(() => {
    window.scrollTo(0, 0); // in braces, because newer browsers return a promise, which React would take for a cleanup function
  }, [section]);
  const [menuOpen, setMenuOpen] = useState(false);
  const { look, dark, change } = useLook();
  useSpokenNews((state?.approvals ?? NONE) as Approval[], (state?.tasks ?? NONE) as AgentTask[], state?.settings);

  // It ended to start again as the new version, which opens a window of its own.
  const updating = connection === 'closed' && whole?.update.percent === 100;
  useEffect(() => {
    if (updating) window.close(); // works for a window that PaneChorus opened
  }, [updating]);

  if (!state || connection !== 'open') {
    return (
      <main className="min-h-screen grid place-items-center p-6 bg-page dark:bg-slate-950 text-center">
        <div className="max-w-md" role="status">
          <PlugZap className="h-8 w-8 mx-auto text-slate-400" />
          <h1 className="mt-4 text-lg font-semibold text-slate-900 dark:text-slate-100">
            {updating ? 'PaneChorus is starting again…' : connection === 'connecting' ? 'Connecting to PaneChorus…' : 'PaneChorus is not connected'}
          </h1>
          {updating && <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">The new version opens in a window of its own. You can close this one.</p>}
          {connection === 'closed' && !updating && (
            <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">
              Start PaneChorus on this computer and use the window it opens. An older window or a bookmark will not work, because the
              address changes on every start.
            </p>
          )}
        </div>
      </main>
    );
  }

  const working = state.tasks.filter(isActive).length;
  const allPaused = state.agents.length > 0 && state.agents.every((a) => a.paused);

  return (
    <Team.Provider value={state}>
    <div className="min-h-screen flex bg-page dark:bg-slate-950 text-slate-900 dark:text-slate-100">
      <Sidebar
        active={section}
        onSelect={setSection}
        defaultAgent={state.agents.find((a) => a.isDefault)}
        working={working}
        asking={state.approvals.length}
        mobileOpen={menuOpen}
        onCloseMobile={() => setMenuOpen(false)}
      />

      <div className="flex-1 min-w-0 flex flex-col">
        <header className="sticky top-0 z-30 h-16 px-4 sm:px-6 flex items-center justify-between gap-3 border-b border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              aria-label="Open navigation menu"
              onClick={() => setMenuOpen(true)}
              className="lg:hidden inline-flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 dark:border-slate-700"
            >
              <Menu className="h-4 w-4" />
            </button>
            <h1 className="text-lg font-bold truncate">{TITLES[section]}</h1>
          </div>
          <div className="flex items-center gap-2">
            {(working > 0 || allPaused) && (
              <Button onClick={() => run(send('POST', '/agents/all/pause', { paused: !allPaused }))}>
                {allPaused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />} <span className="max-sm:sr-only">{allPaused ? 'Resume all' : 'Pause all'}</span>
              </Button>
            )}
            {working > 0 && (
              <Button variant="danger" onClick={() => run(send('POST', '/stop-all'))}>
                <OctagonX className="h-3.5 w-3.5" /> <span className="max-sm:sr-only">Stop all</span>
              </Button>
            )}
            <button
              type="button"
              aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'}
              onClick={() => change({ light: dark ? 'light' : 'dark' })}
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
          </div>
        </header>

        <main className={`flex-1 p-4 sm:p-6 max-w-[1360px] w-full mx-auto space-y-5 ${section === 'chat' ? 'lg:flex lg:h-[calc(100vh-4rem)] lg:flex-none lg:flex-col' : ''}`}>
          {error && (
            <div role="alert" className="pop-in sticky top-20 z-20 flex items-start justify-between gap-3 rounded-2xl shadow-md border border-rose-200 dark:border-rose-900 bg-rose-50 dark:bg-rose-950 px-4 py-3 text-sm text-rose-800 dark:text-rose-200">
              <span className="flex items-start gap-2.5">
                <AlertCircle className="h-4 w-4 shrink-0" />
                {error}
              </span>
              <button type="button" onClick={clearError} className="font-medium underline">
                Dismiss
              </button>
            </div>
          )}
          <UpdateNews state={state} run={run} />
          <ApprovalStack approvals={state.approvals} tasks={state.tasks} run={run} />
          <Oops key={section} onHome={section === 'studio' ? undefined : () => setSection('studio')}>
          <div className={`fade-in space-y-5 ${section === 'chat' ? 'lg:min-h-0 lg:flex-1' : ''}`}>
          {section === 'studio' && <StudioView state={state} run={run} look={look} onOpenAgents={() => setSection('agents')} onOpenSchedule={() => setSection('schedule')} />}
          {section === 'chat' && <GroupChatView state={state} run={run} onOpenStudio={() => setSection('studio')} />}
          {section === 'agents' && <AgentsView state={state} run={run} />}
          {section === 'schedule' && <ScheduleView state={state} run={run} onOpenHome={() => setSection('studio')} />}
          {section === 'history' && <HistoryView sessions={state.sessions} run={run} onAgain={(text) => {
            keep('task', text);
            setSection('studio');
          }} />}
          {section === 'safety' && <SafetyView state={state} run={run} look={look} dark={dark} change={change} />}
          {section === 'system' && <SystemView state={state} run={run} />}
          </div>
          </Oops>
        </main>
      </div>
      {section !== 'studio' && <FinishedToasts tasks={state.tasks} onOpen={() => setSection('studio')} />}
    </div>
    </Team.Provider>
  );
}
