import { Trash2, X } from 'lucide-react';
import { useState } from 'react';
import { send, type Run } from '../api';
import { filterSessions, formatTime, MODE_LABELS, originOf, SOURCE_LABELS, TASK_STATUS } from '../labels';
import type { SessionRecord, TaskStatus } from '../types';
import { StepList } from './StudioView';
import { Button, Card, IconButton, INPUT, Segmented } from './ui';

export function HistoryView({ sessions, run }: { sessions: SessionRecord[]; run: Run }) {
  const [status, setStatus] = useState<'all' | TaskStatus>('all');
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<SessionRecord | null>(null);
  const [confirming, setConfirming] = useState(false);
  const visible = filterSessions(sessions, status, query);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segmented
          label="Outcome"
          value={status}
          onChange={setStatus}
          options={[['all', 'All'], ['completed', 'Completed'], ['failed', 'Failed'], ['denied', 'Denied'], ['stopped', 'Stopped']]}
        />
        <div className="flex gap-2">
          <input type="search" aria-label="Search history" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search" className={INPUT} />
          {sessions.length > 0 &&
            (confirming ? (
              <Button
                variant="danger"
                autoFocus
                onBlur={() => setConfirming(false)}
                onClick={() => {
                  setConfirming(false);
                  void run(send('DELETE', '/history'));
                }}
              >
                Delete all history
              </Button>
            ) : (
              <Button onClick={() => setConfirming(true)}>
                <Trash2 className="h-3.5 w-3.5" /> Clear
              </Button>
            ))}
        </div>
      </div>

      <Card className="!p-0 overflow-x-auto">
        {visible.length === 0 ? (
          <p className="p-8 text-center text-sm text-slate-500 dark:text-slate-400">
            {sessions.length ? 'Nothing matches.' : 'Finished tasks appear here with every step the agent took.'}
          </p>
        ) : (
          <table className="w-full text-left text-sm min-w-[680px]">
            <thead className="text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
              <tr>
                {['Task', 'Agent', 'Mode', 'Outcome', 'Time', 'Tokens'].map((h) => (
                  <th key={h} className="py-3 px-4 font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {visible.map((s) => (
                <tr key={s.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                  <td className="py-3 px-4 max-w-sm">
                    <button type="button" onClick={() => setSelected(s)} className="block w-full text-left font-semibold truncate hover:underline">
                      {s.command}
                    </button>
                    <span className="text-xs text-slate-500 dark:text-slate-400">
                      {formatTime(s.startedAt)} · {SOURCE_LABELS[s.source]}
                    </span>
                  </td>
                  <td className="py-3 px-4">
                    {s.agentName}
                    <span className="block text-xs text-slate-500 dark:text-slate-400">{originOf(s)}</span>
                  </td>
                  <td className="py-3 px-4">{MODE_LABELS[s.mode]}</td>
                  <td className={`py-3 px-4 font-medium ${TASK_STATUS[s.status].tone}`}>{TASK_STATUS[s.status].label}</td>
                  <td className="py-3 px-4 font-mono tabular-nums">{s.durationSec}s</td>
                  <td className="py-3 px-4 font-mono tabular-nums">{s.tokens.toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      {selected && (
        <div role="dialog" aria-modal="true" aria-labelledby="session-title" onKeyDown={(e) => e.key === 'Escape' && setSelected(null)} className="fixed inset-0 z-50 !m-0 flex justify-end bg-slate-950/40">
          <div className="w-full max-w-md h-full overflow-y-auto bg-white dark:bg-slate-900 p-5 shadow-2xl">
            <div className="flex items-start justify-between gap-3">
              <h2 id="session-title" className="text-sm font-semibold break-words">{selected.command}</h2>
              <IconButton label="Close" autoFocus onClick={() => setSelected(null)}>
                <X className="h-4 w-4" />
              </IconButton>
            </div>
            <p className="mt-2 text-sm text-slate-500 dark:text-slate-400">
              {selected.agentName} ({originOf(selected)}) · {MODE_LABELS[selected.mode]} · {selected.approvalsCount} approved ·{' '}
              {selected.overridesCount} mouse takeovers
            </p>
            <p className={`mt-3 text-sm whitespace-pre-wrap ${TASK_STATUS[selected.status].tone}`}>
              {TASK_STATUS[selected.status].label}: {selected.summary}
            </p>
            <StepList steps={selected.steps} />
          </div>
        </div>
      )}
    </div>
  );
}
