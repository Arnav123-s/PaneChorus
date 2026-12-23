import { Gift } from 'lucide-react';
import { useState } from 'react';
import { send, type Run } from '../api';
import { isActive } from '../labels';
import type { StudioState } from '../types';
import { Button, Card, Toggle } from './ui';

/** On top of every page while there is a new version, until the user says "Later". */
export function UpdateNews({ state, run }: { state: StudioState; run: Run }) {
  const [later, setLater] = useState(() => localStorage.getItem('panechorus.later') ?? '');
  const { version, news, percent } = state.update;
  if (!version || (later === version && percent === null)) return null;
  const wait = () => {
    localStorage.setItem('panechorus.later', version);
    setLater(version);
  };
  return (
    <section aria-label="New version" className="rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-5 py-4 flex flex-wrap items-center gap-x-5 gap-y-3">
      <Gift className="h-6 w-6 text-brand shrink-0" />
      <div className="flex-1 min-w-60">
        <p className="font-bold">PaneChorus {version} is here</p>
        {news && (
          <details className="text-sm text-slate-600 dark:text-slate-300">
            <summary className="cursor-pointer">What is new</summary>
            <p className="mt-1 max-h-48 overflow-y-auto whitespace-pre-line">{news}</p>
          </details>
        )}
      </div>
      {percent === null && <Button onClick={wait}>Later</Button>}
      <UpdateButton state={state} run={run} />
    </section>
  );
}

function UpdateButton({ state, run }: { state: StudioState; run: Run }) {
  const { itself, page, percent } = state.update;
  const busy = state.tasks.some(isActive);
  if (!itself) {
    return <a href={page} target="_blank" rel="noreferrer" className="text-sm font-bold underline">Open the download page</a>;
  }
  if (percent !== null) {
    return (
      <div className="w-56 text-sm" role="status">
        {percent < 100 ? `Downloading… ${percent}%` : 'Installing… PaneChorus starts again by itself.'}
        <div className="mt-1.5 h-2.5 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-700" aria-hidden="true">
          <div className="h-full rounded-full bg-brand transition-[width]" style={{ width: `${percent}%` }} />
        </div>
      </div>
    );
  }
  return (
    <Button variant="primary" disabled={busy} title={busy ? 'Your agents are still working.' : undefined} onClick={() => run(send('POST', '/update/install'))}>
      {busy ? 'Update when they are done' : 'Update now'}
    </Button>
  );
}

/** Under Help and status: which version this is, and whether it looks for new ones. */
export function VersionCard({ state, run }: { state: StudioState; run: Run }) {
  const [looking, setLooking] = useState(false);
  const { possible, version, looked, error } = state.update;
  const look = async () => {
    setLooking(true);
    await run(send('POST', '/update/look'));
    setLooking(false);
  };
  return (
    <Card title={`PaneChorus ${state.version}`} action={possible && <Button onClick={() => void look()} disabled={looking || state.update.percent !== null}>{looking ? 'Looking…' : 'Look for a new version'}</Button>}>
      {possible ? (
        <div className="space-y-4 text-sm">
          {version ? (
            <div className="flex flex-wrap items-center justify-between gap-3"><p><b>Version {version}</b> is ready for you.</p><UpdateButton state={state} run={run} /></div>
          ) : (
            looked && <p role="status">You have the newest version.</p>
          )}
          {error && <p className="text-rose-700 dark:text-rose-300">{error}</p>}
          <div className="flex items-start justify-between gap-4">
            <div>
              <p className="font-medium">Look for new versions by itself</p>
              <p className="text-slate-500 dark:text-slate-400">Once a day, on GitHub. Nothing about you is sent, and nothing is installed until you say so.</p>
            </div>
            <Toggle label="Look for new versions by itself" checked={state.settings.lookForUpdates} onChange={(on) => run(send('PUT', '/settings', { settings: { lookForUpdates: on } }))} />
          </div>
        </div>
      ) : (
        <p className="text-sm text-slate-600 dark:text-slate-300">This copy runs from its source, so you update it with git.</p>
      )}
    </Card>
  );
}
