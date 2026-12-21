import { Search, Trash2, X } from 'lucide-react';
import { useState } from 'react';
import type { SessionRecord, SessionStatus } from '../types';
import { filterSessions, getRiskLabel } from '../utils/agentLogic';

interface HistoryViewProps {
  sessions: SessionRecord[];
  onClearHistory: () => void;
}

function statusMeta(status: SessionStatus): { label: string; className: string } {
  switch (status) {
    case 'completed':
      return { label: 'Completed', className: 'text-emerald-700 dark:text-emerald-400' };
    case 'paused':
      return { label: 'Paused', className: 'text-amber-700 dark:text-amber-400' };
    case 'denied':
      return { label: 'Denied', className: 'text-rose-700 dark:text-rose-400' };
    case 'stopped':
    default:
      return { label: 'Stopped', className: 'text-slate-600 dark:text-slate-300' };
  }
}

export function HistoryView({ sessions, onClearHistory }: HistoryViewProps) {
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | SessionStatus>('all');
  const [selected, setSelected] = useState<SessionRecord | null>(null);
  const [confirmClear, setConfirmClear] = useState(false);

  const visible = filterSessions(sessions, query, statusFilter);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
            Session history & safety audit
          </h2>
          <p className="text-sm text-slate-600 dark:text-slate-300 mt-1">
            Inspect every task run, human pointer override, and approved or denied action stored locally in this browser.
          </p>
        </div>

        {sessions.length > 0 && (
          confirmClear ? (
            <div className="inline-flex items-center gap-2">
              <button
                type="button"
                onClick={() => setConfirmClear(false)}
                className="px-3 py-2 rounded-md border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => {
                  onClearHistory();
                  setSelected(null);
                  setConfirmClear(false);
                }}
                className="px-3 py-2 rounded-md bg-rose-600 text-white text-xs font-semibold"
              >
                Clear all logs
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={() => setConfirmClear(true)}
              className="inline-flex h-9 items-center gap-1.5 px-3 rounded-md border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 whitespace-nowrap"
            >
              <Trash2 className="h-3.5 w-3.5" /> Clear history
            </button>
          )
        )}
      </div>

      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div
          role="tablist"
          aria-label="Filter sessions by status"
          className="inline-flex items-center p-0.5 rounded-md bg-slate-200/70 dark:bg-slate-800 self-start"
        >
          {(
            [
              ['all', 'All'],
              ['completed', 'Completed'],
              ['paused', 'Paused'],
              ['denied', 'Denied'],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={statusFilter === id}
              onClick={() => setStatusFilter(id)}
              className={`px-3 py-1.5 rounded text-xs font-medium transition-colors whitespace-nowrap ${
                statusFilter === id
                  ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-sm'
                  : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <label className="relative flex items-center w-full sm:w-64">
          <Search className="h-4 w-4 text-slate-400 absolute left-3 pointer-events-none" />
          <input
            type="search"
            aria-label="Search session history"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search commands or agents"
            className="w-full h-9 pl-9 pr-3 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs text-slate-900 dark:text-slate-100 placeholder:text-slate-400"
          />
        </label>
      </div>

      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-x-auto">
        {visible.length === 0 ? (
          <div className="p-8 text-center">
            <p className="text-sm font-medium text-slate-900 dark:text-slate-100">
              No sessions recorded yet
            </p>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
              Run a command or walkthrough in Live Studio to populate your audit log.
            </p>
          </div>
        ) : (
          <table className="w-full text-left border-collapse min-w-[680px]">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 text-xs font-medium text-slate-500 dark:text-slate-400">
                <th className="py-3 px-4">Command</th>
                <th className="py-3 px-4">Agent</th>
                <th className="py-3 px-4">Mode</th>
                <th className="py-3 px-4">Outcome</th>
                <th className="py-3 px-4 text-right">Duration</th>
                <th className="py-3 px-4 text-right">Overrides</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-xs">
              {visible.map((session) => {
                const st = statusMeta(session.status);
                const when = new Date(session.startedAt).toLocaleString([], {
                  month: 'short',
                  day: 'numeric',
                  hour: '2-digit',
                  minute: '2-digit',
                });

                return (
                  <tr
                    key={session.id}
                    onClick={() => setSelected(session)}
                    className="cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/40 transition-colors"
                  >
                    <td className="py-3.5 px-4">
                      <p className="font-medium text-slate-900 dark:text-slate-100 max-w-sm truncate">
                        {session.command}
                      </p>
                      <p className="text-[11px] font-mono tabular-nums text-slate-500 dark:text-slate-400 mt-0.5">
                        {when} ·{' '}
                        {session.source === 'live_ai'
                          ? 'Live plan'
                          : session.source === 'group_chat'
                            ? 'Group chat'
                            : session.source === 'proactive'
                              ? 'Proactive'
                              : 'Walkthrough'}
                      </p>
                    </td>
                    <td className="py-3.5 px-4 text-slate-700 dark:text-slate-300 whitespace-nowrap">
                      {session.agentName}
                    </td>
                    <td className="py-3.5 px-4 text-slate-600 dark:text-slate-300 whitespace-nowrap">
                      {session.mode === 'co_work'
                        ? 'Co-Work'
                        : session.mode === 'guide'
                          ? 'Guide'
                          : 'Control'}
                    </td>
                    <td className={`py-3.5 px-4 font-medium ${st.className}`}>
                      {st.label}
                    </td>
                    <td className="py-3.5 px-4 text-right font-mono tabular-nums text-slate-600 dark:text-slate-300">
                      {session.durationSec}s
                    </td>
                    <td className="py-3.5 px-4 text-right font-mono tabular-nums text-slate-600 dark:text-slate-300">
                      {session.overridesCount}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {/* Selected Session Detail Drawer */}
      {selected && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="session-detail-title"
          className="fixed inset-0 z-50 flex justify-end bg-slate-950/40"
        >
          <div className="w-full max-w-md h-full bg-white dark:bg-slate-900 border-l border-slate-200 dark:border-slate-800 shadow-2xl flex flex-col">
            <div className="px-5 py-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between gap-2">
              <h3
                id="session-detail-title"
                className="text-sm font-semibold text-slate-900 dark:text-slate-100"
              >
                Session details
              </h3>
              <button
                type="button"
                aria-label="Close session details"
                onClick={() => setSelected(null)}
                className="p-1 rounded text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="p-5 overflow-y-auto space-y-4 text-xs flex-1">
              <div>
                <p className="text-slate-500 dark:text-slate-400">Instruction</p>
                <p className="text-sm font-semibold text-slate-900 dark:text-slate-100 mt-1">
                  {selected.command}
                </p>
                <p className="text-slate-500 dark:text-slate-400 mt-1 font-mono tabular-nums">
                  {selected.agentName} · {selected.mode} · {selected.approvalsCount} approvals · {selected.overridesCount} overrides
                </p>
              </div>

              <div className="divide-y divide-slate-100 dark:divide-slate-800 border-t border-slate-200 dark:border-slate-800">
                {selected.steps.map((step, i) => (
                  <div key={step.id} className="py-3 space-y-1">
                    <p className="font-semibold text-slate-900 dark:text-slate-100">
                      {i + 1}. {step.title}
                    </p>
                    <p className="text-slate-600 dark:text-slate-300">{step.resultNote}</p>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">
                      {step.targetApp} · {getRiskLabel(step.riskCategory)} · {step.status}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
