import { Check, ChevronDown, Lightbulb, Loader2, Mic, MicOff, MousePointer2, MousePointerBan, Pause, Play, Square, Users, X } from 'lucide-react';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { fetchScreen, send, type Run } from '../api';
import { isActive, MODE_LABELS, TASK_STATUS } from '../labels';
import type { AgentProfile, AgentTask, DesktopMode, StudioState } from '../types';
import { Avatar, Button, Card, IconButton, INPUT, Segmented } from './ui';

const MODE_HINTS: Record<DesktopMode, string> = {
  co_work: 'Agents work next to you in their own windows. Your mouse and keyboard stay yours, unless you lend them for a step.',
  guide: 'The agent points at each step on your screen and you do it yourself.',
  control: 'One agent uses your real mouse. Move the mouse to take over at any time.',
};

const EXAMPLES = [
  'Open Notepad and write a short to-do list for today',
  'Tell me how much space my temporary files use',
  'Open Calculator and work out 128 times 46',
];

export function StudioView({ state, run, onOpenAgents }: { state: StudioState; run: Run; onOpenAgents: () => void }) {
  const [agentId, setAgentId] = useState('auto');
  const [mode, setMode] = useState<DesktopMode>(state.policy.defaultMode);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState<'run' | 'team' | 'ideas' | null>(null);
  const ready = state.agents.filter((a) => a.lastStatus === 'ready');
  const chosen = agentId === 'all' || state.agents.some((a) => a.id === agentId) ? agentId : 'auto';
  const tasks = [...state.tasks].reverse();

  const start = async (kind: 'run' | 'team', value = text) => {
    if (!value.trim()) return;
    setBusy(kind);
    const request = kind === 'team' ? send('POST', '/team', { goal: value }) : send('POST', '/tasks', { agentId: chosen, task: value, mode });
    if (await run(request)) setText('');
    setBusy(null);
  };

  const suggest = async () => {
    setBusy('ideas');
    await run(send('POST', '/suggestions'));
    setBusy(null);
  };

  return (
    <div className="space-y-5">
      {state.desktopNote && (
        <Notice>{state.desktopNote}{!state.desktopAvailable && ' Group chat still works.'}</Notice>
      )}
      {ready.length === 0 && (
        <Notice>
          No agent is ready yet.{' '}
          <button type="button" onClick={onOpenAgents} className="font-semibold underline">
            Set one up
          </button>
        </Notice>
      )}

      <Card>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            void start('run');
          }}
          className="space-y-3"
        >
          <div className="flex flex-wrap items-center gap-3">
            <select aria-label="Agent" value={chosen} onChange={(e) => setAgentId(e.target.value)} className={`${INPUT} !w-auto min-w-44`}>
              <option value="auto">Auto: best agent for the task</option>
              <option value="all">Every ready agent, same task</option>
              {state.agents.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                  {a.paused ? ' (paused)' : a.lastStatus === 'ready' ? '' : ' (not ready)'}
                </option>
              ))}
            </select>
            <Segmented label="Mode" value={mode} options={Object.entries(MODE_LABELS) as [DesktopMode, string][]} onChange={setMode} />
            <p className="text-xs text-slate-500 dark:text-slate-400 basis-full xl:basis-auto">{MODE_HINTS[mode]}</p>
          </div>
          <div className="flex flex-col sm:flex-row gap-2">
            <input
              aria-label="Task"
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="What should be done on this computer?"
              className={`${INPUT} !h-10 !text-sm sm:flex-1`}
            />
            <div className="flex gap-2">
              <VoiceButton
                onText={(spoken) => {
                  setText(spoken);
                  if (state.policy.voiceAutoSend) void start('run', spoken);
                }}
              />
              <Button type="submit" variant="primary" className="!h-10" disabled={!text.trim() || busy !== null}>
                {busy === 'run' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />} Run
              </Button>
              <Button
                className="!h-10"
                disabled={!text.trim() || busy !== null}
                onClick={() => void start('team')}
                title="One agent splits the goal, then every ready agent works on its own part"
              >
                {busy === 'team' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Users className="h-3.5 w-3.5" />}
                {busy === 'team' ? 'Splitting…' : 'Split across agents'}
              </Button>
            </div>
          </div>
        </form>
      </Card>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
        <div className="xl:col-span-7 space-y-5 min-w-0">
          <LiveScreen available={state.desktopAvailable} />
          <Card
            title="Suggestions"
            hint="An agent looks at the titles of your open windows and proposes tasks. Nothing runs until you accept."
            action={
              <Button onClick={() => void suggest()} disabled={busy !== null || !state.desktopAvailable}>
                {busy === 'ideas' ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Lightbulb className="h-3.5 w-3.5" />} Suggest
              </Button>
            }
          >
            <ul className="divide-y divide-slate-100 dark:divide-slate-800">
              {state.suggestions.map((s) => (
                <li key={s.id} className="py-3 flex items-start justify-between gap-3">
                  <div className="min-w-0 text-xs">
                    <p className="font-semibold">{s.task}</p>
                    <p className="mt-0.5 text-slate-500 dark:text-slate-400">{s.reason}</p>
                  </div>
                  <div className="flex gap-1">
                    <IconButton label="Accept suggestion" onClick={() => run(send('POST', `/suggestions/${s.id}`, { accept: true }))}>
                      <Check className="h-4 w-4" />
                    </IconButton>
                    <IconButton label="Dismiss suggestion" onClick={() => run(send('POST', `/suggestions/${s.id}`, { accept: false }))}>
                      <X className="h-4 w-4" />
                    </IconButton>
                  </div>
                </li>
              ))}
            </ul>
          </Card>
        </div>

        <div className="xl:col-span-5 space-y-3 min-w-0">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Agent activity</h2>
            {tasks.some((t) => !isActive(t)) && (
              <button type="button" onClick={() => run(send('POST', '/tasks/clear'))} className="text-xs text-slate-500 dark:text-slate-400 hover:underline">
                Clear finished
              </button>
            )}
          </div>
          {tasks.length === 0 ? (
            <Card>
              <p className="text-xs text-slate-500 dark:text-slate-400">Nothing is running. Try one of these:</p>
              <div className="mt-3 space-y-2">
                {EXAMPLES.map((example) => (
                  <button
                    key={example}
                    type="button"
                    onClick={() => setText(example)}
                    className="w-full text-left px-3 py-2.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs hover:border-[#0067C0]/60"
                  >
                    {example}
                  </button>
                ))}
              </div>
            </Card>
          ) : (
            tasks.map((task) => (
              <TaskCard key={task.id} task={task} agent={state.agents.find((a) => a.id === task.agentId)} run={run} />
            ))
          )}
        </div>
      </div>
    </div>
  );
}

function Notice({ children }: { children: React.ReactNode }) {
  return (
    <p className="rounded-lg border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/40 px-4 py-3 text-xs text-amber-900 dark:text-amber-200">
      {children}
    </p>
  );
}

function TaskCard({ task, agent, run }: { task: AgentTask; agent?: AgentProfile; run: Run }) {
  const paused = agent?.paused === true;
  const pointer = agent?.showPointer !== false;
  const active = isActive(task);
  const [open, setOpen] = useState(true);
  const status = TASK_STATUS[task.status];
  return (
    <Card>
      <div className="flex items-start gap-3">
        <Avatar tag={task.shortTag.slice(0, 2).toUpperCase()} color={task.color} />
        <div className="min-w-0 flex-1">
          <p className="text-xs">
            <span className="font-semibold">{task.agentName}</span>
            <span className={`ml-2 font-medium ${status.tone}`}>{status.label}</span>
          </p>
          <p className="mt-0.5 text-sm break-words">{task.task}</p>
          <p className="mt-1 text-[11px] text-slate-500 dark:text-slate-400 truncate tabular-nums">
            {MODE_LABELS[task.mode]} · {task.steps.length} steps · {task.tokens.toLocaleString()} tokens
            {task.window && ` · ${task.window}`}
          </p>
        </div>
        {active ? (
          <div className="flex">
            <IconButton
              label={pointer ? `Hide ${task.agentName}'s pointer` : `Show ${task.agentName}'s pointer`}
              onClick={() => run(send('POST', `/agents/${task.agentId}/pointer`, { shown: !pointer }))}
            >
              {pointer ? <MousePointer2 className="h-3.5 w-3.5" /> : <MousePointerBan className="h-3.5 w-3.5" />}
            </IconButton>
            <IconButton
              label={paused ? `Resume ${task.agentName}` : `Pause ${task.agentName}`}
              onClick={() => run(send('POST', `/agents/${task.agentId}/pause`, { paused: !paused }))}
            >
              {paused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
            </IconButton>
            <IconButton label={`Stop ${task.agentName}`} onClick={() => run(send('POST', `/tasks/${task.id}/stop`))}>
              <Square className="h-3.5 w-3.5" />
            </IconButton>
          </div>
        ) : (
          <IconButton label={open ? 'Hide steps' : 'Show steps'} onClick={() => setOpen((o) => !o)}>
            <ChevronDown className={`h-4 w-4 transition-transform ${open ? 'rotate-180' : ''}`} />
          </IconButton>
        )}
      </div>
      {open && task.steps.length > 0 && <StepList steps={task.steps} />}
      {task.summary && (
        <p className={`mt-3 pt-3 border-t border-slate-100 dark:border-slate-800 text-xs whitespace-pre-wrap break-words ${task.status === 'failed' ? 'text-rose-700 dark:text-rose-400' : ''}`}>
          {task.summary}
        </p>
      )}
    </Card>
  );
}

const STEP_TONE = {
  completed: 'text-emerald-700 dark:text-emerald-400',
  failed: 'text-rose-700 dark:text-rose-400',
  denied: 'text-amber-700 dark:text-amber-400',
  awaiting_approval: 'text-amber-700 dark:text-amber-400',
  active: 'text-[#0067C0] dark:text-sky-300',
  stopped: 'text-slate-500',
};
const STEP_LABEL = {
  completed: 'Done',
  failed: 'Did not work',
  denied: 'Denied',
  awaiting_approval: 'Waiting for you',
  active: 'Working',
  stopped: 'Stopped',
};

export function StepList({ steps }: { steps: AgentTask['steps'] }) {
  return (
    <ol className="mt-3 space-y-2.5 border-l-2 border-slate-100 dark:border-slate-800 pl-3.5 ml-4">
      {steps.map((step) => (
        <li key={step.id} className="text-xs">
          <p className="font-medium break-words">
            {step.title} <span className={STEP_TONE[step.status]}>{STEP_LABEL[step.status]}</span>
          </p>
          {step.result && (
            <p className="mt-0.5 text-slate-500 dark:text-slate-400 whitespace-pre-wrap break-words max-h-32 overflow-auto">{step.result}</p>
          )}
        </li>
      ))}
    </ol>
  );
}

function LiveScreen({ available }: { available: boolean }) {
  const [on, setOn] = useState(true);
  const [image, setImage] = useState('');
  const [note, setNote] = useState('');

  useEffect(() => {
    if (!on || !available) return;
    const abort = new AbortController();
    let timer = 0;
    let url = '';
    const load = async () => {
      if (!document.hidden) {
        try {
          const next = URL.createObjectURL(await fetchScreen(abort.signal));
          URL.revokeObjectURL(url);
          url = next;
          setImage(next);
          setNote('');
        } catch (cause) {
          if (abort.signal.aborted) return;
          setNote(cause instanceof Error ? cause.message : 'The screen is not available.');
        }
      }
      timer = window.setTimeout(load, 1000);
    };
    void load();
    return () => {
      abort.abort();
      window.clearTimeout(timer);
      URL.revokeObjectURL(url);
      setImage('');
    };
  }, [on, available]);

  return (
    <Card
      title="Your screen, live"
      hint="Stays on this computer. Agents get pictures only if you choose that under Safety & Usage."
      action={available && <Button onClick={() => setOn((v) => !v)}>{on ? 'Hide' : 'Show'}</Button>}
    >
      <div className="aspect-video rounded-lg bg-slate-100 dark:bg-slate-800 overflow-hidden grid place-items-center text-xs text-slate-500 dark:text-slate-400">
        {image && on ? (
          <img src={image} alt="Live view of this computer's screen" className="h-full w-full object-contain" />
        ) : (
          note || (!available ? 'Not available here' : on ? 'Loading…' : 'Hidden')
        )}
      </div>
    </Card>
  );
}

interface Recognition {
  lang: string;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

function VoiceButton({ onText }: { onText: (text: string) => void }) {
  const [listening, setListening] = useState(false);
  const recognition = useRef<Recognition | null>(null);
  const win = window as unknown as Record<string, (new () => Recognition) | undefined>;
  const Speech = win.SpeechRecognition ?? win.webkitSpeechRecognition;
  useEffect(() => () => recognition.current?.stop(), []);
  if (!Speech) return null;

  const toggle = () => {
    if (listening) return recognition.current?.stop();
    const next = new Speech();
    next.lang = navigator.language || 'en-US';
    next.onresult = (event) => {
      const spoken = event.results[0]?.[0]?.transcript?.trim();
      if (spoken) onText(spoken);
    };
    next.onerror = () => setListening(false);
    next.onend = () => setListening(false);
    recognition.current = next;
    setListening(true);
    next.start();
  };
  return (
    <Button
      onClick={toggle}
      aria-label={listening ? 'Stop dictation' : 'Dictate'}
      title="Dictate. Your browser's speech service turns your voice into text."
      className={`!h-10 !w-10 !px-0 ${listening ? '!text-rose-600 !border-rose-500' : ''}`}
    >
      {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
    </Button>
  );
}
