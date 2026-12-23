import { RotateCcw, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { send, type Run } from '../api';
import { filterSessions, formatTime, lasted, MODE_LABELS, originOf, SOURCE_LABELS, TASK_STATUS } from '../labels';
import type { SessionRecord, TaskStatus } from '../types';
import { Buddy } from './Buddy';
import { StepList } from './StudioView';
import { Button, Card, Drawer, Empty, INPUT, Segmented, Twice } from './ui';

export function HistoryView({ sessions, run, onAgain }: { sessions: SessionRecord[]; run: Run; onAgain: (task: string) => void }) {
  const [status, setStatus] = useState<'all' | TaskStatus>('all');
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<SessionRecord | null>(null);
  const visible = filterSessions(sessions, status, query);

  if (!sessions.length) {
    return (
      <Card>
        <Empty pet={<Buddy color="var(--color-brand)" size={64} />} title="Nothing has happened yet">
          <p>Everything your agents finish is noted here, with every step they took. So you can always look up what they did.</p>
          <Button variant="primary" className="mt-4" onClick={() => onAgain('')}>Give them something to do</Button>
        </Empty>
      </Card>
    );
  }
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segmented
          label="Outcome"
          value={status}
          onChange={setStatus}
          options={[['all', 'All'], ...(['completed', 'failed', 'denied', 'stopped'] as const).map((s) => [s, TASK_STATUS[s].label] as const)]}
        />
        <div className="flex gap-2">
          <input type="search" aria-label="Search history" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search" className={INPUT} />
          <Twice sure="Delete all history" onYes={() => void run(send('DELETE', '/history'))}><Trash2 className="h-3.5 w-3.5" /> Clear</Twice>
        </div>
      </div>

      <Card className="!p-0 overflow-x-auto">
        {visible.length === 0 ? (
          <p className="p-8 text-center text-sm text-slate-500 dark:text-slate-400">
            Nothing matches. <button type="button" onClick={() => { setStatus('all'); setQuery(''); }} className="font-semibold underline">Show everything</button>
          </p>
        ) : (
          <table className="w-full text-left text-sm">
            <thead className="text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800">
              <tr>
                {[['Task', ''], ['Agent', 'max-md:hidden'], ['How', 'max-lg:hidden'], ['Outcome', ''], ['Took', 'max-md:hidden'], ['Tokens', 'max-lg:hidden']].map(([h, wide]) => (
                  <th key={h} className={`py-3 px-4 font-medium ${wide}`}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {visible.map((s) => (
                <tr key={s.id} onClick={() => setSelected(s)} className="cursor-pointer transition-colors hover:bg-slate-50 dark:hover:bg-slate-800/40">
                  <td className="w-full max-w-0 py-3 px-4 md:w-auto md:max-w-sm">
                    <button type="button" className="block w-full text-left font-semibold truncate hover:underline">
                      {s.command}
                    </button>
                    <span className="text-xs text-slate-500 dark:text-slate-400">
                      {formatTime(s.startedAt)} · <span className="md:hidden">{s.agentName}</span><span className="max-md:hidden">{SOURCE_LABELS[s.source]}</span>
                    </span>
                  </td>
                  <td className="py-3 px-4 max-md:hidden">
                    {s.agentName}
                    <span className="block text-xs text-slate-500 dark:text-slate-400">{originOf(s)}</span>
                  </td>
                  <td className="py-3 px-4 max-lg:hidden">{MODE_LABELS[s.mode]}</td>
                  <td className={`py-3 px-4 font-medium whitespace-nowrap ${TASK_STATUS[s.status].tone}`}>{TASK_STATUS[s.status].label}</td>
                  <td className="py-3 px-4 tabular-nums whitespace-nowrap max-md:hidden">{lasted(s.durationSec)}</td>
                  <td className="py-3 px-4 tabular-nums max-lg:hidden">{s.tokens.toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      {selected && (
        <Drawer title={selected.command} onClose={() => setSelected(null)}>
          <p className="mt-2 text-sm text-slate-500 dark:text-slate-400">
            {[
              selected.agentName, originOf(selected), formatTime(selected.startedAt), lasted(selected.durationSec),
              selected.approvalsCount > 0 && `You said yes ${selected.approvalsCount === 1 ? 'once' : `${selected.approvalsCount} times`}`,
              selected.overridesCount > 0 && `You took the mouse back ${selected.overridesCount === 1 ? 'once' : `${selected.overridesCount} times`}`,
            ].filter(Boolean).join(' · ')}
          </p>
          <p className="mt-4 text-sm whitespace-pre-wrap break-words">
            <b className={TASK_STATUS[selected.status].tone}>{TASK_STATUS[selected.status].label}</b> {selected.summary}
          </p>
          <StepList steps={selected.steps} />
          <Button className="mt-5" onClick={() => onAgain(selected.command)}><RotateCcw className="h-4 w-4" /> Use this task again</Button>
        </Drawer>
      )}
    </div>
  );
}
