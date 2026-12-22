import { Check, ShieldAlert, X } from 'lucide-react';
import { send, type Run } from '../api';
import { RISK_LABELS } from '../labels';
import type { AgentTask, Approval } from '../types';
import { Buddy } from './Buddy';
import { Button } from './ui';

/** Everything that waits for the user. Shown on every page, because that agent stands still until it is answered. The others work on. */
export function ApprovalStack({ approvals, tasks, run }: { approvals: Approval[]; tasks: AgentTask[]; run: Run }) {
  const paused = tasks.filter((t) => t.status === 'paused' && t.pausedBy === 'mouse');
  if (!approvals.length && !paused.length) return null;
  const decide = (id: string, approve: boolean, remember = false) => run(send('POST', `/approvals/${id}`, { approve, remember }));

  return (
    <section aria-label="Waiting for you" aria-live="polite" className="space-y-3">
      {approvals.map((a) => {
        const guide = a.kind === 'guide';
        const borrow = a.kind === 'borrow';
        return (
          <article
            key={a.id}
            className={`pop-in rounded-2xl border-2 p-5 shadow-md bg-white dark:bg-slate-900 ${
              guide ? 'border-brand/50' : 'border-amber-400 dark:border-amber-600'
            }`}
          >
            <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
              <div className="shrink-0"><Buddy agentId={a.agentId} color={a.color} mood="asking" size={56} name={a.agentName} /></div>
              <div className="min-w-0 flex-1">
                <p className={`flex items-center gap-1.5 text-sm font-semibold ${guide ? 'text-brand dark:text-brand-soft' : 'text-amber-700 dark:text-amber-400'}`}>
                  {!guide && <ShieldAlert className="h-4 w-4" />}
                  {guide ? 'Your turn' : borrow ? 'May this agent use your mouse or keyboard for a moment?' : `Needs your OK: ${RISK_LABELS[a.riskCategory].toLowerCase()}`}
                </p>
                <h2 className="mt-1 text-base font-semibold break-words">
                  {a.agentName} {guide ? 'asks you to:' : 'wants to:'} {a.title}
                </h2>
                {a.window && <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">In window: {a.window}</p>}
                {a.exact && (
                  <pre className="mt-2 max-h-40 overflow-auto rounded-lg bg-slate-100 dark:bg-slate-800 px-3 py-2 text-sm whitespace-pre-wrap break-words">
                    {a.exact}
                  </pre>
                )}
                {a.reason && !guide && <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">Why you are asked: {a.reason}</p>}
                {a.detail && <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">The agent says: {a.detail}</p>}
                {a.review && (
                  <p className={`mt-2 text-sm ${a.review.verdict === 'be_careful' ? 'text-rose-700 dark:text-rose-400' : 'text-slate-600 dark:text-slate-300'}`}>
                    Second opinion from {a.review.agentName}: {a.review.opinion}
                  </p>
                )}
              </div>
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => decide(a.id, false)}>
                  <X className="h-3.5 w-3.5" /> {guide ? 'End' : borrow ? 'Not now' : 'No'}
                </Button>
                {a.canRemember && <Button onClick={() => decide(a.id, true, true)}>Always, for this task</Button>}
                <Button variant="primary" onClick={() => decide(a.id, true)}>
                  <Check className="h-3.5 w-3.5" /> {guide ? 'Done, next' : borrow ? 'Yes, once' : 'Yes, do it'}
                </Button>
              </div>
            </div>
          </article>
        );
      })}
      {paused.map((t) => (
        <article key={t.id} className="rounded-2xl border-2 border-amber-400 dark:border-amber-600 bg-white dark:bg-slate-900 p-4 flex flex-wrap items-center justify-between gap-3">
          <p className="text-base font-semibold flex items-center gap-3">
            <Buddy agentId={t.agentId} color={t.color} mood="sleeping" size={44} name={t.agentName} />
            You moved the mouse, so {t.agentName} is paused.
          </p>
          <div className="flex gap-2">
            <Button onClick={() => run(send('POST', `/tasks/${t.id}/stop`))}>Stop</Button>
            <Button variant="primary" onClick={() => run(send('POST', `/tasks/${t.id}/resume`))}>Resume</Button>
          </div>
        </article>
      ))}
    </section>
  );
}
