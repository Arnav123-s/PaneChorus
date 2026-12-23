import {
  Ban, Calculator, CalendarClock, Check, ChevronDown, Crown, CircleAlert, CircleCheck, CircleHelp, HardDrive, Lightbulb, Loader2, Monitor, MousePointer2,
  MousePointerBan, Pause, Pencil, Play, RotateCcw, Sparkles, Square, Undo2, Users, X,
} from 'lucide-react';
import { useContext, useEffect, useRef, useState, type FormEvent } from 'react';
import { fetchPicture, fetchScreen, send, type Run } from '../api';
import { doingNow, formatTime, isActive, MODE_LABELS, moodOf, plainStep, plainSummary, originOf, RANK_LABELS, TASK_STATUS, teamsOf } from '../labels';
import type { AgentProfile, AgentTask, DesktopMode, StudioState } from '../types';
import { useKept } from '../kept';
import { Away } from './Away';
import { Buddy, still, Team } from './Buddy';
import { Meadow } from './Meadow';
import { RankTag } from './RankTag';
import { Planner } from './ScheduleView';
import { Setup } from './Setup';
import { useLives } from './useLives';
import type { Look } from '../looks';
import { heardWhen, newWish, whenSays, type Wish } from '../schedule';
import { understand } from '../voice';
import { VoiceButton } from './VoiceButton';
import { Button, Card, IconButton, INPUT, Segmented, Twice } from './ui';

const MODE_HINTS: Record<DesktopMode, string> = {
  co_work: 'Agents work in their own windows while you keep using your mouse and keyboard.',
  guide: 'The agent points at each step on your screen, and you do it yourself.',
  control: 'One agent uses your real mouse. Move the mouse to take it back at any time.',
};

export function StudioView({ state, run, look, onOpenAgents, onOpenSchedule }: { state: StudioState; run: Run; look: Look; onOpenAgents: () => void; onOpenSchedule: () => void }) {
  const [agentId, setAgentId] = useState('auto');
  const [mode, setMode] = useState<DesktopMode>(state.policy.defaultMode);
  const [text, setText] = useKept('task');
  const [options, setOptions] = useState(false);
  const [share, setShare] = useState(true);
  const [busy, setBusy] = useState<'run' | 'team' | 'ideas' | null>(null);
  const [voiceProblem, setVoiceProblem] = useState('');
  const [planning, setPlanning] = useState<Wish | null>(null);
  const planned = heardWhen(text);
  const box = useRef<HTMLInputElement>(null);
  const ready = state.agents.filter((a) => a.lastStatus === 'ready');
  const checked = [...state.agents, ...(state.starters ?? [])].every((a) => a.lastStatus !== 'unknown');
  const chosen = agentId === 'all' || ready.some((a) => a.id === agentId && !a.paused) ? agentId : 'auto';
  const canShare = state.agents.some((a) => !a.paused && (a.permissions.delegateTasks || (a.rank ?? 'helper') !== 'helper'));
  const together = chosen === 'all' && share && canShare;
  const tasks = [...state.tasks].reverse();
  // It worked before, so this is not the first start: the user needs to know what is wrong, and not how to begin.
  const away = ready.length === 0 && state.agents.some((a) => a.paidBy || a.lastModel);

  const field = useRef<HTMLDivElement>(null);
  const moods = new Map(ready.map((a) => [a.id, moodOf(tasks.find((t) => t.agentId === a.id && isActive(t)), a)]));
  const { lives, treat, hold, drop } = useLives(field, ready.map((a) => ({ id: a.id, free: moods.get(a.id) === 'idle' })));

  const teams = teamsOf(state.tasks);
  // Who rests is in the meadow, and who works is on the card of its task. Only who sleeps or hides until you call it is here.
  const alone = state.agents.filter((a) => (a.paused || a.showPointer === false) && a.lastStatus === 'ready' && !state.tasks.some((t) => t.agentId === a.id && isActive(t)));
  const finished = tasks.filter((t) => !isActive(t));

  const list = useRef<HTMLDivElement>(null);
  const started = useRef(false);
  const newest = tasks[0]?.id;
  useEffect(() => {
    // What the user just started must not begin somewhere below the window.
    if (started.current) list.current?.scrollIntoView({ block: 'nearest', behavior: still() ? 'auto' : 'smooth' });
    started.current = false;
  }, [newest]);
  useEffect(() => {
    if (matchMedia('(pointer: fine)').matches) box.current?.focus({ preventScroll: true });
  }, [ready.length > 0]);

  const change = (task: AgentTask) => {
    setText(task.task);
    if (ready.some((a) => a.id === task.agentId)) setAgentId(task.agentId);
    window.scrollTo({ top: 0, behavior: still() ? 'auto' : 'smooth' });
    box.current?.focus({ preventScroll: true });
  };
  const again = (task: AgentTask) => {
    started.current = true;
    void run(send('POST', '/tasks', { agentId: task.agentId, task: task.task, mode: task.mode }));
  };

  const start = async (kind: 'run' | 'team', value = text, who = chosen) => {
    if (!value.trim()) return;
    setBusy(kind);
    started.current = true;
    const request = kind === 'team' ? send('POST', '/team', { goal: value }) : send('POST', '/tasks', { agentId: who, task: value, mode });
    if (await run(request)) setText('');
    setBusy(null);
  };

  const hear = (spoken: string) => {
    const meant = understand(spoken, ready.filter((a) => !a.paused));
    if (meant.kind === 'stop') return void run(send('POST', '/stop-all'));
    if (meant.kind !== 'task') return void run(send('POST', '/agents/all/pause', { paused: meant.kind === 'pause' }));
    setText(meant.text);
    if (meant.agentId) setAgentId(meant.agentId);
    const when = heardWhen(meant.text);
    if (state.policy.voiceAutoSend && when && when.repeat !== 'once') plan(meant.text, meant.agentId ?? chosen); // "every morning" is not now
    else if (state.policy.voiceAutoSend) void start(!meant.agentId && together ? 'team' : 'run', meant.text, meant.agentId ?? chosen);
  };

  /** The planner, with everything that is known already. */
  const plan = (said = text, who = chosen) => setPlanning({ ...(heardWhen(said) ?? { ...newWish(), task: said.trim() }), agentId: who === 'all' ? 'auto' : who });

  const suggest = async () => {
    setBusy('ideas');
    await run(send('POST', '/suggestions'));
    setBusy(null);
  };

  const editor = { windows: 'Notepad', linux: 'the text editor', mac: 'TextEdit' }[state.system];
  const examples: [typeof Pencil, string][] = [
    [Pencil, `Open ${editor} and write a short to-do list for today`],
    [Calculator, 'Open Calculator and work out 128 times 46'],
    [HardDrive, 'Tell me how much free space this computer has'],
  ];

  return (
    <div className="space-y-5">
      {state.desktopNote && (
        <Notice>{state.desktopNote}{!state.desktopAvailable && ' Chat still works.'}</Notice>
      )}
      {away && checked && <Away agents={state.agents} run={run} onMore={onOpenAgents} />}
      {ready.length === 0 && !checked && (
        <p role="status" className="fade-in flex items-center justify-center gap-3 rounded-3xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-10 text-sm text-slate-600 dark:text-slate-300">
          <Loader2 className="h-5 w-5 animate-spin" /> Looking for your agents…
        </p>
      )}
      {ready.length === 0 && !away && checked && <Setup state={state} run={run} onMore={onOpenAgents} />}

      {ready.length > 0 && (
        <section className="overflow-hidden rounded-3xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm">
          <Meadow title="What can we do for you?" look={look} field={field} treat={treat} onTreat={drop}>
            <fieldset aria-label="Agent">
              <legend className="sr-only">Who should do it?</legend>
              <div className="flex flex-wrap items-end justify-center gap-x-5 gap-y-4">
                {ready.map((a) => (
                  <Who key={a.id} id={a.id} name={a.name} chosen={chosen} onChoose={setAgentId} disabled={a.paused} note={a.paused ? 'paused' : ''} rank={a.rank} tall>
                    <span
                      data-pet={a.id} className="block" onPointerEnter={() => hold(a.id, true)} onPointerLeave={() => hold(a.id, false)}
                      style={lives[a.id] && { transform: `translateX(${lives[a.id].x}px)`, transition: `transform ${lives[a.id].ms}ms steps(${lives[a.id].steps})` }}
                    >
                      <Buddy agentId={a.id} color={a.cursorColor} size={64} mood={moods.get(a.id)} life={lives[a.id]} />
                    </span>
                  </Who>
                ))}
              </div>
              <div className="mt-4 flex flex-wrap justify-center gap-2">
                <Who id="auto" name="Whoever fits best" chosen={chosen} onChoose={setAgentId}><Sparkles className="h-4 w-4" /></Who>
                {ready.length > 1 && <Who id="all" name="All of them" chosen={chosen} onChoose={setAgentId}><Users className="h-4 w-4" /></Who>}
              </div>
            </fieldset>
          </Meadow>
          <div className="p-5 sm:p-6">
          <form
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              void start(together ? 'team' : 'run');
            }}
            className="space-y-3"
          >
            <div className="flex flex-col sm:flex-row gap-2">
              <input
                ref={box}
                aria-label="Task"
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="Say it in your own words"
                className={`${INPUT} !h-13 !text-base sm:flex-1`}
              />
              <div className="flex gap-2">
                {state.settings.voice && <VoiceButton state={state} onText={hear} onProblem={setVoiceProblem} />}
                <Button type="submit" variant="primary" className="!h-13 !px-7 !text-base flex-1" disabled={!text.trim() || busy !== null}>
                  {busy === 'run' || busy === 'team' ? <Loader2 className="h-5 w-5 animate-spin" /> : <Play className="h-5 w-5" />}
                  {busy === 'team' ? 'Sharing it out…' : 'Start'}
                </Button>
              </div>
            </div>

            {voiceProblem && <p role="status" className="text-sm text-amber-800 dark:text-amber-200">{voiceProblem}</p>}

            {planned && (
              <div className="pop-in flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl bg-brand/10 px-4 py-3">
                <CalendarClock className="h-5 w-5 shrink-0 text-brand dark:text-brand-soft" />
                <p className="min-w-48 flex-1 text-sm">Not now, but later? <b>{whenSays(planned)}</b></p>
                <Button onClick={() => plan()}>Schedule it</Button>
              </div>
            )}

            {chosen === 'all' && canShare && (
              <div className="pop-in flex flex-wrap items-center gap-x-4 gap-y-2">
                <Segmented
                  label="All of them" value={share ? 'share' : 'each'} onChange={(v) => setShare(v === 'share')}
                  options={[['share', 'Share it between agents'], ['each', 'Everyone does all of it']]}
                />
                <p className="text-sm text-slate-600 dark:text-slate-300">
                  {share ? 'One agent splits it up, and each does its own part.' : 'To compare what they come up with.'}
                </p>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
              {!together && <>
                <button
                  type="button" aria-expanded={options} onClick={() => setOptions((o) => !o)}
                  className="inline-flex items-center gap-1 rounded-lg py-1 text-sm font-semibold text-slate-600 dark:text-slate-300 hover:underline"
                >
                  <ChevronDown className={`h-4 w-4 transition-transform ${options ? 'rotate-180' : ''}`} /> How they work{!options && `: ${MODE_LABELS[mode].toLowerCase()}`}
                </button>
                {options && (
                  <>
                    <Segmented label="How" value={mode} options={Object.entries(MODE_LABELS) as [DesktopMode, string][]} onChange={setMode} />
                    <p className="pop-in text-sm text-slate-600 dark:text-slate-300 flex-1 min-w-60">{MODE_HINTS[mode]}</p>
                  </>
                )}
              </>}
              {!planned && (
                <button type="button" onClick={() => plan()} className="ml-auto inline-flex items-center gap-1.5 rounded-lg py-1 text-sm font-semibold text-slate-600 dark:text-slate-300 hover:underline">
                  <CalendarClock className="h-4 w-4" /> Later or regularly
                </button>
              )}
            </div>
          </form>

          {tasks.length === 0 && (
            <div className="mt-5">
              <p className="text-sm font-medium text-slate-600 dark:text-slate-300">Or try one of these:</p>
              <div className="mt-2 grid sm:grid-cols-3 gap-3">
                {examples.map(([Icon, example]) => (
                  <button
                    key={example}
                    type="button"
                    onClick={() => {
                      setText(example);
                      box.current?.focus();
                    }}
                    className="group flex items-start gap-3 text-left p-4 rounded-2xl border border-slate-200 dark:border-slate-700 text-sm transition hover:-translate-y-0.5 hover:border-brand hover:shadow-md"
                  >
                    <Icon className="h-5 w-5 shrink-0 text-brand dark:text-brand-soft transition group-hover:scale-110" />
                    {example}
                  </button>
                ))}
              </div>
            </div>
          )}
          </div>
        </section>
      )}

      {planning && (
        <Planner
          agents={state.agents} first={planning} onClose={() => setPlanning(null)}
          onSaved={() => {
            setText('');
            onOpenSchedule();
          }}
        />
      )}

      <Desktops state={state} run={run} />

      {teams.map((group) => (
        <section key={group.id} aria-label="Working together" className="pop-in rounded-3xl border-2 border-dashed border-brand/40 bg-brand/5 p-4">
          <p className="flex flex-wrap items-center gap-x-2 text-sm">
            <Users className="h-4 w-4 text-brand dark:text-brand-soft" />
            <b>Working together:</b> <span className="min-w-0 break-words">{group.goal}</span>
            <span className="ml-auto text-slate-600 dark:text-slate-300">{group.parts.filter((t) => !isActive(t)).length} of {group.parts.length} parts finished</span>
          </p>
          <div className="mt-3 grid grid-cols-[repeat(auto-fill,minmax(230px,1fr))] gap-3">
            {group.parts.map((part) => {
              const agent = state.agents.find((a) => a.id === part.agentId);
              return agent && <TeamMember key={part.id} agent={agent} task={part} run={run} />;
            })}
          </div>
        </section>
      ))}

      {alone.length > 0 && (
        <section aria-label="Paused or hidden" className="grid grid-cols-[repeat(auto-fill,minmax(230px,1fr))] gap-3">
          {alone.map((agent) => (
            <TeamMember key={agent.id} agent={agent} run={run} />
          ))}
        </section>
      )}

      {/* On the first start there is only one thing to do, so nothing else is on the page. */}
      {(ready.length > 0 || away || tasks.length > 0) && <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
        <div ref={list} className="scroll-mt-20 scroll-mb-6 xl:col-span-5 xl:order-2 space-y-3 min-w-0">
          <div className="flex items-center justify-between min-h-6">
            <h2 className="text-base font-semibold">Tasks</h2>
            {finished.length > 0 && (
              finished.some((t) => t.changes > 0)
                ? <Twice className="!h-8 !px-3" sure="Clear, and keep all changes" title="Afterwards these changes can no longer be undone here." onYes={() => void run(send('POST', '/tasks/clear'))}>Clear finished</Twice>
                : <Button className="!h-8 !px-3" onClick={() => run(send('POST', '/tasks/clear'))}>Clear finished</Button>
            )}
          </div>
          {tasks.length === 0 && (
            <p className="rounded-2xl border border-dashed border-slate-300 dark:border-slate-700 p-6 text-center text-sm text-slate-500 dark:text-slate-400">
              Nothing to do yet. What you start appears here, step by step.
            </p>
          )}
          {tasks.map((task) => <TaskCard key={task.id} task={task} run={run} onAgain={ready.some((a) => a.id === task.agentId) ? () => again(task) : undefined} onChange={() => change(task)} />)}
        </div>
        <div className="xl:col-span-7 space-y-5 min-w-0">
          <LiveScreen available={state.desktopAvailable} />
          {ready.length > 0 && (
            <Card
              title="Need an idea?"
              hint="An agent looks at the names of your open windows and proposes something. Nothing starts until you say yes."
              action={
                <Button onClick={() => void suggest()} disabled={busy !== null || !state.desktopAvailable}>
                  {busy === 'ideas' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Lightbulb className="h-4 w-4" />} Suggest
                </Button>
              }
            >
              {state.suggestions.length > 0 && <ul className="divide-y divide-slate-100 dark:divide-slate-800">
                {state.suggestions.map((s) => (
                  <li key={s.id} className="py-3 flex items-start justify-between gap-3">
                    <div className="min-w-0 text-sm">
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
              </ul>}
            </Card>
          )}
        </div>
      </div>}
    </div>
  );
}

/** Choose who works by clicking on a pet, or on one of the two signs below them. */
function Who({ id, name, chosen, onChoose, disabled = false, note = '', rank, tall = false, children }: {
  id: string; name: string; chosen: string; onChoose: (id: string) => void; disabled?: boolean; note?: string; rank?: AgentProfile['rank']; tall?: boolean; children: React.ReactNode;
}) {
  const on = chosen === id;
  const sign = `inline-flex items-center gap-1.5 rounded-full border-2 px-3 py-1 text-sm font-bold transition group-has-focus-visible:outline-2 group-has-focus-visible:outline-offset-2 group-has-focus-visible:outline-brand ${
    on ? 'border-white dark:border-slate-200 bg-brand text-white shadow-sm' : 'border-transparent bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-100 group-hover:border-brand/50'
  }`;
  const words = (
    <>
      {rank && rank !== 'helper' && <Crown aria-label={RANK_LABELS[rank]} className="h-3.5 w-3.5 text-amber-500" />}
      <span>{name}</span>
      {note && <span className="font-medium opacity-80">({note})</span>}
    </>
  );
  return (
    <label className={`group inline-flex flex-col items-center gap-2 ${disabled ? '' : 'cursor-pointer'}`}>
      <input type="radio" name="agent" className="sr-only" checked={on} disabled={disabled} onChange={() => onChoose(id)} />
      {tall && children}
      <span className={sign}>{!tall && children}{words}</span>
    </label>
  );
}

function Notice({ children }: { children: React.ReactNode }) {
  return (
    <p className="rounded-2xl border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/40 px-4 py-3 text-sm text-amber-900 dark:text-amber-200">
      {children}
    </p>
  );
}

/** The way to the desktops that agents have for themselves, and back. Only there once an agent uses one. */
function Desktops({ state, run }: { state: StudioState; run: Run }) {
  const open = state.rooms?.open ?? [];
  if (!open.length) return null;
  const places = [{ key: '', name: 'My desktop' }, ...open];
  return (
    <nav aria-label="Desktops" className="pop-in flex flex-wrap gap-3">
      {places.map(({ key, name }) => {
        const there = state.rooms?.visiting === key;
        const agent = state.agents.find((a) => a.id === key);
        const guests = agent ? [agent] : state.agents.filter((a) => key === 'team' && a.desktop === 'team');
        return (
          <button
            key={key} type="button" aria-current={there || undefined}
            onClick={() => run(send('POST', '/rooms/visit', { key }))}
            className={`flex min-w-40 flex-1 items-center gap-3 rounded-2xl border-2 bg-white dark:bg-slate-900 p-3 text-left transition hover:-translate-y-0.5 sm:max-w-72 ${there ? 'border-brand' : 'border-slate-200 dark:border-slate-700 hover:border-slate-400'}`}
          >
            {guests.length ? <span className="flex -space-x-3">{guests.slice(0, 3).map((a) => <Buddy key={a.id} agentId={a.id} color={a.cursorColor} size={36} />)}</span> : <Monitor className="h-7 w-7 text-brand dark:text-brand-soft" />}
            <span className="min-w-0 text-sm">
              <b className="block break-words">{agent ? `${agent.name}’s desktop` : key ? 'Agents’ desktop' : name}</b>
              <span className="text-slate-600 dark:text-slate-300">{there ? 'You are here' : key ? 'Go and look' : 'Go back'}</span>
            </span>
          </button>
        );
      })}
    </nav>
  );
}

/** One agent, and what it is doing this very moment. */
function TeamMember({ agent, task, run }: { agent: AgentProfile; task?: AgentTask; run: Run }) {
  const state = useContext(Team);
  const paused = agent.paused === true;
  const pointer = agent.showPointer !== false;
  const working = task && isActive(task);
  const partners = state.agents.filter((a) => task?.partners.includes(a.id)).map((a) => a.name);
  return (
    <article className="flex items-center gap-3 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm p-3.5" style={task ? { borderColor: agent.cursorColor } : undefined}>
      <Buddy agentId={agent.id} color={agent.cursorColor} size={52} mood={moodOf(task, agent)} name={agent.name} />
      <div className="min-w-0 flex-1">
        <p className="font-semibold truncate">{agent.name}{agent.rank && agent.rank !== 'helper' && <RankTag rank={agent.rank} />}</p>
        <p className="text-xs text-slate-500 dark:text-slate-400 line-clamp-2">{originOf(agent)}</p>
        <p className="text-sm text-slate-600 dark:text-slate-300 line-clamp-2">{task ? doingNow(task) : paused ? 'Taking a nap' : 'Ready when you are'}</p>
        {partners.length > 0 && <p className="text-xs text-slate-500 dark:text-slate-400 truncate">with {partners.join(', ')}</p>}
        {(working || paused || !pointer) && <div className="-ml-2 mt-0.5"><Controls agent={agent} task={working ? task : undefined} run={run} /></div>}
      </div>
    </article>
  );
}

/** Pause, pointer and stop, for one agent and what it does now. */
function Controls({ agent, task, run }: { agent: AgentProfile; task?: AgentTask; run: Run }) {
  const paused = agent.paused === true;
  const pointer = agent.showPointer !== false;
  return (
    <div className="flex">
      {(task || paused) && (
        <IconButton
          label={paused ? `Resume ${agent.name}` : `Pause ${agent.name}`}
          onClick={() => run(send('POST', `/agents/${agent.id}/pause`, { paused: !paused }))}
        >
          {paused ? <Play className="h-4 w-4" /> : <Pause className="h-4 w-4" />}
        </IconButton>
      )}
      {(task || !pointer) && ( // a hidden one can always be brought back here
        <IconButton
          label={pointer ? `Hide ${agent.name}'s pointer` : `Show ${agent.name}'s pointer`}
          onClick={() => run(send('POST', `/agents/${agent.id}/pointer`, { shown: !pointer }))}
        >
          {pointer ? <MousePointer2 className="h-4 w-4" /> : <MousePointerBan className="h-4 w-4" />}
        </IconButton>
      )}
      {task && (
        <IconButton label={`Stop ${agent.name}`} onClick={() => run(send('POST', `/tasks/${task.id}/stop`))}>
          <Square className="h-4 w-4" />
        </IconButton>
      )}
    </div>
  );
}

const STEP_ICON = {
  completed: <CircleCheck className="h-4.5 w-4.5 text-emerald-600 dark:text-emerald-400" />,
  failed: <CircleAlert className="h-4.5 w-4.5 text-amber-600 dark:text-amber-400" />,
  denied: <Ban className="h-4.5 w-4.5 text-slate-500" />,
  awaiting_approval: <CircleHelp className="h-4.5 w-4.5 text-amber-600 dark:text-amber-400" />,
  active: <Loader2 className="h-4.5 w-4.5 animate-spin text-brand dark:text-brand-soft" />,
  stopped: <Square className="h-4.5 w-4.5 text-slate-500" />,
};

/** What an agent drew. Asked for with the secret, so it cannot be a plain address in the page. */
function Drawing({ task }: { task: AgentTask }) {
  const [source, setSource] = useState('');
  useEffect(() => {
    let gone = false;
    let url = '';
    fetchPicture(task.id).then((blob) => {
      if (gone) return;
      url = URL.createObjectURL(blob);
      setSource(url);
    }).catch(() => setSource('')); // it was moved, renamed or taken back
    return () => {
      gone = true;
      URL.revokeObjectURL(url);
    };
  }, [task.id, task.picture, task.changes]);
  return source ? <img src={source} alt={`${task.agentName} drew: ${task.picture.replace(/\.png$/, '')}`} className="pop-in mt-3 w-full max-w-md rounded-xl border border-slate-200 dark:border-slate-700" /> : null;
}

function TaskCard({ task, run, onAgain, onChange }: { task: AgentTask; run: Run; onAgain?: () => void; onChange: () => void }) {
  const [undoing, setUndoing] = useState(false);
  const [undone, setUndone] = useState('');
  const [details, setDetails] = useState(false);
  const status = TASK_STATUS[task.status];
  const active = isActive(task);
  const { agents } = useContext(Team);
  const agent = agents.find((a) => a.id === task.agentId);
  const partners = agents.filter((a) => task.partners.includes(a.id)).map((a) => a.name);
  const missed = ['failed', 'stopped', 'denied'].includes(task.status);
  return (
    <section
      aria-label={`${task.agentName}: ${task.task}`} style={active ? { borderColor: task.color } : undefined}
      className={`pop-in rounded-2xl bg-white dark:bg-slate-900 p-5 shadow-sm ${active ? 'border-2' : 'border border-slate-200 dark:border-slate-800'}`}
    >
      <div className="flex items-start gap-3">
        <Buddy agentId={task.agentId} color={task.color} size={44} mood={moodOf(task)} />
        <div className="min-w-0 flex-1">
          <p className="flex flex-wrap items-baseline gap-x-2 text-sm">
            <span className="font-semibold">{task.agentName}</span>
            <span className={`font-medium ${status.tone}`}>{status.label}</span>
            <time dateTime={task.startedAt} className="ml-auto text-xs text-slate-500 dark:text-slate-400">{formatTime(task.startedAt)}</time>
          </p>
          {agent && <p className="text-xs text-slate-500 dark:text-slate-400 truncate">{originOf(agent)}{partners.length > 0 && `, with ${partners.join(', ')}`}</p>}
          <p className="mt-1 text-base break-words">{task.task}</p>
        </div>
      </div>
      {active && agent && !task.team && (
        <div className="mt-2 -mb-1 flex items-center justify-between gap-3">
          <p aria-live="polite" className="min-w-0 truncate text-sm text-slate-600 dark:text-slate-300">{doingNow(task)}</p>
          <Controls agent={agent} task={task} run={run} />
        </div>
      )}
      {task.plan.length > 0 && (
        <ul aria-label="Plan" className="mt-3 flex flex-wrap gap-1.5">
          {task.plan.map((part, n) => {
            const now = active && !part.done && (n === 0 || task.plan[n - 1].done);
            return (
              <li key={n} className={`inline-flex max-w-full items-center gap-1 rounded-full px-2.5 py-1 text-xs font-medium ${
                part.done ? 'bg-emerald-100 dark:bg-emerald-950 text-emerald-900 dark:text-emerald-200'
                  : now ? 'bg-brand/15 text-slate-900 dark:text-slate-100 ring-1 ring-brand' : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300'}`}>
                {part.done && <Check className="h-3.5 w-3.5 shrink-0" />}
                <span className="truncate">{part.text}</span>
                <span className="sr-only">{part.done ? ' (done)' : now ? ' (now)' : ''}</span>
              </li>
            );
          })}
        </ul>
      )}
      {!details && task.steps.length > 0 && (
        <ol className="mt-3 ml-1 space-y-2">
          {task.steps.filter((s) => s.action !== 'wait').map((step) => (
            <li key={step.id} className="pop-in flex items-start gap-2.5 text-sm">
              <span className="mt-px shrink-0" title={STEP_LABEL[step.status]}>{STEP_ICON[step.status]}<span className="sr-only">{STEP_LABEL[step.status]}: </span></span>
              <span className="min-w-0 break-words">
                {plainStep(step)}
                {step.answeredBy && <span className="text-slate-500 dark:text-slate-400"> ({step.answeredBy} said {step.status === 'denied' ? 'no' : 'yes'})</span>}
              </span>
            </li>
          ))}
        </ol>
      )}
      {details && <StepList steps={task.steps} />}
      {task.picture && <Drawing task={task} />}
      {!active && task.summary && (
        <p className={`mt-3 rounded-xl px-3.5 py-2.5 text-sm whitespace-pre-wrap break-words ${
          task.status === 'completed' ? 'bg-emerald-50 dark:bg-emerald-950/40 text-emerald-900 dark:text-emerald-200'
            : task.status === 'failed' ? 'bg-rose-50 dark:bg-rose-950/40 text-rose-900 dark:text-rose-200' : 'bg-slate-100 dark:bg-slate-800'
        }`}>
          {details ? task.summary : plainSummary(task)}
        </p>
      )}
      {!active && (task.changes > 0 || missed) && (
        <div className="mt-3 flex flex-wrap gap-2">
          {missed && onAgain && <Button variant={task.status === 'failed' ? 'primary' : 'outline'} onClick={onAgain}><RotateCcw className="h-4 w-4" /> Try again</Button>}
          {missed && <Button onClick={onChange}><Pencil className="h-4 w-4" /> Say it differently</Button>}
          {task.changes > 0 && (
            <Button
              disabled={undoing}
              onClick={async () => {
                setUndoing(true);
                await run(send('POST', `/tasks/${task.id}/undo`).then((answer) => setUndone((answer as { result: string }).result)));
                setUndoing(false);
              }}
            >
              <Undo2 className="h-4 w-4" /> Undo changes
            </Button>
          )}
        </div>
      )}
      {undone && <p role="status" className="mt-3 text-sm text-slate-600 dark:text-slate-300 break-words">{undone}</p>}
      {(task.steps.length > 0 || task.status === 'completed') && (
        <div className="mt-2 flex items-center gap-4 text-xs text-slate-500 dark:text-slate-400">
          {task.steps.length > 0 && <button type="button" aria-expanded={details} onClick={() => setDetails((d) => !d)} className="inline-flex shrink-0 items-center gap-1 py-1 font-medium hover:underline">
            <ChevronDown className={`h-4 w-4 transition-transform ${details ? 'rotate-180' : ''}`} /> {details ? 'Fewer details' : 'Details'}
          </button>}
          {task.status === 'completed' && !details && <button type="button" onClick={onChange} className="ml-auto inline-flex items-center gap-1 py-1 font-medium hover:underline"><RotateCcw className="h-3.5 w-3.5" /> Use again</button>}
          {details && <span className="ml-auto truncate tabular-nums">{MODE_LABELS[task.mode]} · {task.tokens.toLocaleString()} tokens{task.window && ` · ${task.window}`}</span>}
        </div>
      )}
    </section>
  );
}

const STEP_TONE = {
  completed: 'text-emerald-700 dark:text-emerald-400',
  failed: 'text-rose-700 dark:text-rose-400',
  denied: 'text-amber-700 dark:text-amber-400',
  awaiting_approval: 'text-amber-700 dark:text-amber-400',
  active: 'text-brand dark:text-brand-soft',
  stopped: 'text-slate-500',
};
const STEP_LABEL = {
  completed: 'Done',
  failed: 'Did not work',
  denied: 'Not allowed',
  awaiting_approval: 'Waiting for you',
  active: 'Working',
  stopped: 'Stopped',
};

export function StepList({ steps }: { steps: AgentTask['steps'] }) {
  return (
    <ol className="mt-3 space-y-2.5 border-l-2 border-slate-100 dark:border-slate-800 pl-3.5 ml-4">
      {steps.map((step) => (
        <li key={step.id} className="text-sm">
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
  const [on, setOn] = useState(() => localStorage.getItem('panechorus.screen') === 'true');
  const toggle = () => {
    localStorage.setItem('panechorus.screen', String(!on));
    setOn(!on);
  };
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
      hint="Only you see this. It stays on this computer."
      action={available && <Button onClick={toggle}>{on ? 'Hide' : 'Show'}</Button>}
    >
      {on && <div className="aspect-video rounded-lg bg-slate-100 dark:bg-slate-800 overflow-hidden grid place-items-center text-sm text-slate-500 dark:text-slate-400">
        {image ? (
          <img src={image} alt="Live view of this computer's screen" className="h-full w-full object-contain" />
        ) : (
          note || (available ? 'Loading…' : 'Not available here')
        )}
      </div>}
    </Card>
  );
}
