import { useEffect, useRef, useState } from 'react';
import { isActive, moodOf, plainSummary } from '../labels';
import type { AgentTask } from '../types';
import { Buddy } from './Buddy';

/** Says that an agent is done while the user looks at another page. */
export function FinishedToasts({ tasks, onOpen }: { tasks: AgentTask[]; onOpen: () => void }) {
  const working = useRef(new Set<string>());
  const [shown, setShown] = useState<string[]>([]);

  useEffect(() => {
    const finished = tasks.filter((t) => !isActive(t) && working.current.has(t.id)).map((t) => t.id);
    working.current = new Set(tasks.filter(isActive).map((t) => t.id));
    if (!finished.length) return;
    setShown((ids) => [...ids, ...finished]);
    window.setTimeout(() => setShown((ids) => ids.filter((id) => !finished.includes(id))), 6000);
  }, [tasks]);

  return (
    <div aria-live="polite" className="fixed bottom-5 right-5 z-40 space-y-3 pointer-events-none">
      {shown.map((id) => {
        const task = tasks.find((t) => t.id === id);
        return (
          task && (
            <button
              key={id}
              type="button"
              onClick={onOpen}
              className="pop-in pointer-events-auto flex w-80 items-center gap-3 rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 text-left shadow-xl"
            >
              <Buddy agentId={task.agentId} color={task.color} mood={moodOf(task)} size={44} />
              <span className="min-w-0 text-sm">
                <b className="block">{task.agentName}</b>
                <span className="line-clamp-2 text-slate-600 dark:text-slate-300">{plainSummary(task)}</span>
              </span>
            </button>
          )
        );
      })}
    </div>
  );
}
