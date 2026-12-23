import { Loader2, RotateCcw } from 'lucide-react';
import { useEffect, useState } from 'react';
import { send, type Run } from '../api';
import { AGENT_STATUS, originOf } from '../labels';
import type { AgentProfile } from '../types';
import { Buddy } from './Buddy';
import { Button } from './ui';

/** Runs on this computer, so that looking for it costs nothing. */
const nearby = (a: AgentProfile) => a.provider === 'openai_compatible' && /\/\/(127\.0\.0\.1|localhost)[:/]/.test(a.endpoint);

const help = (a: AgentProfile) =>
  nearby(a) && a.endpoint.includes(':11434') ? 'Open the Ollama app on this computer. This page notices it by itself.'
    : nearby(a) ? 'Start the program that runs its model. This page notices it by itself.'
      : a.lastMessage;

/** Agents that worked before and do not answer now: what is wrong with each, and one button to look again. */
export function Away({ agents, run, onMore }: { agents: AgentProfile[]; run: Run; onMore: () => void }) {
  const [checking, setChecking] = useState(false);
  const local = agents.filter(nearby).map((a) => a.id).join();

  useEffect(() => {
    if (!local) return;
    const timer = window.setInterval(() => {
      if (!document.hidden) for (const id of local.split(',')) void send('POST', `/agents/${id}/test`).catch(() => undefined);
    }, 5000);
    return () => window.clearInterval(timer);
  }, [local]);

  const check = async () => {
    setChecking(true);
    await run(Promise.all(agents.map((a) => send('POST', `/agents/${a.id}/test`))));
    setChecking(false);
  };

  return (
    <section aria-label="Nobody is reachable" className="pop-in rounded-3xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm p-6 sm:p-8">
      <div className="flex flex-wrap items-center gap-4">
        <div className="min-w-60 flex-1">
          <h2 className="text-xl font-bold">{agents.length === 1 ? `${agents[0].name} does not answer right now.` : 'Your agents do not answer right now.'}</h2>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">Nothing is lost. Your agents, tasks and chats are all still here.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button onClick={onMore}>My agents</Button>
          <Button variant="primary" disabled={checking} onClick={() => void check()}>
            {checking ? <Loader2 className="h-4 w-4 animate-spin" /> : <RotateCcw className="h-4 w-4" />} {checking ? 'Looking…' : 'Look again'}
          </Button>
        </div>
      </div>
      <ul className="mt-5 space-y-3">
        {agents.map((a) => (
          <li key={a.id} className="flex items-start gap-3 rounded-2xl bg-slate-50 dark:bg-slate-800/60 p-4">
            <Buddy agentId={a.id} color={a.cursorColor} size={48} mood="away" />
            <div className="min-w-0 text-sm">
              <p><b>{a.name}</b> <span className={`font-medium ${AGENT_STATUS[a.lastStatus].tone}`}>{AGENT_STATUS[a.lastStatus].label}</span></p>
              <p className="text-xs text-slate-500 dark:text-slate-400">{originOf(a)}</p>
              <p className="mt-1 break-words">{help(a)}</p>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
