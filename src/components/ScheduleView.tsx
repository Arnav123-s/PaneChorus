import { CalendarClock, FolderOpen, Image, ListTodo, Loader2, Pencil, Play, Plus, Trash2 } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { send, type Run } from '../api';
import { doingNow, formatTime, moodOf, plainSummary, TASK_STATUS } from '../labels';
import { dayOf, DAYS, HOURS, newWish, nextSays, whenSays, type Wish } from '../schedule';
import type { AgentProfile, ScheduledTask, StudioState } from '../types';
import { Buddy } from './Buddy';
import { Button, Card, Drawer, Empty, Field, INPUT, More, Segmented, Toggle } from './ui';

export function ScheduleView({ state, run, onOpenHome }: { state: StudioState; run: Run; onOpenHome: () => void }) {
  const [open, setOpen] = useState<{ wish: Wish; id?: string } | null>(null);
  const items = [...state.schedule].sort((a, b) => Number(b.on) - Number(a.on) || a.next.localeCompare(b.next));
  const editor = { windows: 'Notepad', linux: 'the text editor', mac: 'TextEdit' }[state.system];
  const examples: [typeof Pencil, Wish][] = [
    [ListTodo, { ...newWish(), task: `Open ${editor} and write a short to-do list for today`, days: [0, 1, 2, 3, 4], time: '08:30' }],
    [FolderOpen, { ...newWish(), task: 'Tidy my Downloads folder', days: [4], time: '17:00' }],
    [Image, { ...newWish(), task: 'Draw a sunny meadow and set it as my wallpaper', days: [0] }],
  ];
  return (
    <div className="space-y-5">
      {items.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="min-w-60 flex-1 text-sm text-slate-600 dark:text-slate-300"><Needs /></p>
          <Button variant="primary" onClick={() => setOpen({ wish: newWish() })}><Plus className="h-4 w-4" /> New scheduled task</Button>
        </div>
      )}
      {items.length === 0 && (
        <Card>
          <Empty pet={<Buddy color="var(--color-brand)" size={64} />} title="Something your agents could do regularly?">
            <p>Give them a task for later, or one that comes back every day. <Needs /></p>
            <Button variant="primary" className="mt-4" onClick={() => setOpen({ wish: newWish() })}><Plus className="h-4 w-4" /> New scheduled task</Button>
          </Empty>
          <p className="text-sm font-medium text-slate-600 dark:text-slate-300">Or start with one of these:</p>
          <div className="mt-2 grid sm:grid-cols-3 gap-3">
            {examples.map(([Icon, wish]) => (
              <button
                key={wish.task} type="button" onClick={() => setOpen({ wish })}
                className="group flex items-start gap-3 text-left p-4 rounded-2xl border border-slate-200 dark:border-slate-700 text-sm transition hover:-translate-y-0.5 hover:border-brand hover:shadow-md"
              >
                <Icon className="h-5 w-5 shrink-0 text-brand dark:text-brand-soft transition group-hover:scale-110" />
                <span>{wish.task}<span className="mt-1 block text-slate-500 dark:text-slate-400">{whenSays(wish)}</span></span>
              </button>
            ))}
          </div>
        </Card>
      )}
      <ul className="space-y-3">
        {items.map((item) => (
          <Item key={item.id} item={item} state={state} run={run} onOpenHome={onOpenHome} onChange={() => setOpen({ id: item.id, wish: { ...newWish(), ...item } })} />
        ))}
      </ul>
      {open && <Planner agents={state.agents} first={open.wish} id={open.id} onClose={() => setOpen(null)} />}
    </div>
  );
}

function Needs() {
  return <>PaneChorus has to be open for it; the small cat next to the clock is enough. Anything risky still waits for your OK.</>;
}

function Item({ item, state, run, onOpenHome, onChange }: { item: ScheduledTask; state: StudioState; run: Run; onOpenHome: () => void; onChange: () => void }) {
  const agent = state.agents.find((a) => a.id === item.agentId);
  const task = state.tasks.find((t) => t.id === item.taskId);
  const past = state.sessions.find((s) => s.id === item.last?.taskId);
  const over = item.repeat === 'once' && !item.on;
  const status = item.last && (item.last.status === 'missed' ? { label: 'Did not start', tone: 'text-amber-700 dark:text-amber-400' } : TASK_STATUS[item.last.status]);
  const who = agent?.name ?? (item.agentId ? 'Whoever fits best' : 'Its agent was removed');
  return (
    <li aria-label={item.task} className={`pop-in rounded-2xl border bg-white dark:bg-slate-900 p-4 sm:p-5 shadow-sm ${task ? 'border-brand' : 'border-slate-200 dark:border-slate-800'}`}>
      <div className="flex items-start gap-3">
        <span className={item.on || task ? '' : 'opacity-50'}>
          <Buddy agentId={task?.agentId ?? agent?.id} color={agent?.cursorColor ?? 'var(--color-brand)'} size={48} mood={task ? moodOf(task) : item.on ? 'idle' : 'sleeping'} name={agent?.name} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-base font-semibold break-words">{item.task}</p>
          <p className="mt-0.5 text-sm text-slate-600 dark:text-slate-300">
            {whenSays(item)} · <span className={item.agentId ? '' : 'font-medium text-amber-700 dark:text-amber-400'}>{who}</span>
          </p>
          {item.on && !task && !item.waiting && item.repeat !== 'once' && <p className="mt-0.5 text-sm text-slate-500 dark:text-slate-400">Next: {nextSays(item.next)}</p>}
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {!over && item.agentId && <Toggle label={`Switch “${item.task}” ${item.on ? 'off' : 'on'}`} checked={item.on} onChange={(on) => void run(send('POST', `/schedule/${item.id}/${on ? 'on' : 'off'}`))} />}
          <More label={`More for “${item.task}”`} items={[
            { icon: <Play className="h-4 w-4" />, text: 'Do it now', disabled: Boolean(task) || !item.agentId, onClick: () => void run(send('POST', `/schedule/${item.id}/run`)) },
            { icon: <Pencil className="h-4 w-4" />, text: 'Change', onClick: onChange },
            { icon: <Trash2 className="h-4 w-4" />, text: 'Delete', danger: true, onClick: () => void run(send('DELETE', `/schedule/${item.id}`)) },
          ]} />
        </div>
      </div>
      {task && (
        <button type="button" onClick={onOpenHome} className="mt-3 flex w-full items-center gap-2 rounded-xl bg-brand/10 px-3.5 py-2.5 text-left text-sm font-medium hover:underline">
          <Loader2 className="h-4 w-4 shrink-0 animate-spin" /> <span className="min-w-0 truncate">{task.agentName}: {doingNow(task)}</span> <span className="ml-auto shrink-0">Watch</span>
        </button>
      )}
      {!task && item.waiting && (
        <p role="status" className="mt-3 rounded-xl bg-amber-50 dark:bg-amber-950/40 px-3.5 py-2.5 text-sm text-amber-900 dark:text-amber-200 break-words">
          It is time, but it cannot start yet: {item.waiting} It tries again for an hour.
        </p>
      )}
      {!task && !item.waiting && item.last && status && (
        <p className="mt-3 rounded-xl bg-slate-100 dark:bg-slate-800 px-3.5 py-2.5 text-sm break-words">
          <b className={status.tone}>{status.label}</b> <span className="text-slate-500 dark:text-slate-400">{formatTime(item.last.at)}</span>
          <span className="mt-0.5 block line-clamp-3">{past ? plainSummary(past) : item.last.summary}</span>
        </p>
      )}
    </li>
  );
}

/** Asks what, who and when. For a new one, and to change one. */
export function Planner({ agents, first, id, onClose, onSaved }: { agents: AgentProfile[]; first: Wish; id?: string; onClose: () => void; onSaved?: () => void }) {
  const [wish, setWish] = useState(first);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const change = (values: Partial<Wish>) => setWish((now) => ({ ...now, ...values }));
  const gone = wish.agentId !== 'auto' && !agents.some((a) => a.id === wish.agentId);
  const save = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setProblem('');
    try {
      await (id ? send('PUT', `/schedule/${id}`, wish) : send('POST', '/schedule', wish));
      onClose();
      onSaved?.();
    } catch (cause) {
      setProblem(cause instanceof Error ? cause.message : String(cause));
      setBusy(false);
    }
  };
  return (
    <Drawer title={id ? 'Change this scheduled task' : 'New scheduled task'} onClose={onClose}>
      <form onSubmit={(event) => void save(event)} className="mt-4 space-y-5">
        <Field label="What should they do?">
          <textarea
            value={wish.task} onChange={(e) => change({ task: e.target.value })} rows={3} maxLength={4000} required placeholder="Say it in your own words"
            className={`${INPUT} !h-auto py-2.5`}
          />
        </Field>
        <Field label="Who?">
          <select value={gone ? '' : wish.agentId} onChange={(e) => change({ agentId: e.target.value })} required className={INPUT}>
            {gone && <option value="" disabled>Choose somebody</option>}
            <option value="auto">Whoever fits best</option>
            {agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select>
        </Field>
        <div className="space-y-3">
          <p className="text-sm font-medium text-slate-700 dark:text-slate-300">When?</p>
          <Segmented label="How often" value={wish.repeat} onChange={(repeat) => change({ repeat })} options={[['once', 'Once'], ['days', 'On these days'], ['hours', 'Every few hours']]} />
          {wish.repeat === 'days' && (
            <div role="group" aria-label="Days" className="flex flex-wrap gap-1.5">
              {DAYS.map((name, day) => {
                const on = wish.days.includes(day);
                return (
                  <button
                    key={name} type="button" aria-pressed={on} aria-label={name}
                    onClick={() => change({ days: on ? wish.days.filter((d) => d !== day) : [...wish.days, day].sort() })}
                    className={`h-10 min-w-12 rounded-xl border-2 px-2 text-sm font-bold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand ${
                      on ? 'border-brand bg-brand text-white' : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:border-brand/50'}`}
                  >
                    {name.slice(0, 3)}
                  </button>
                );
              })}
            </div>
          )}
          {wish.repeat === 'hours' ? (
            <Field label="How often?" hint="The first time is that long from now.">
              <select value={wish.hours} onChange={(e) => change({ hours: Number(e.target.value) })} className={INPUT}>
                {HOURS.map((n) => <option key={n} value={n}>{n === 1 ? 'Every hour' : `Every ${n} hours`}</option>)}
              </select>
            </Field>
          ) : (
            <div className="grid grid-cols-2 gap-3">
              {wish.repeat === 'once' && <Field label="Day"><input type="date" required min={dayOf(new Date())} value={wish.date} onChange={(e) => change({ date: e.target.value })} className={INPUT} /></Field>}
              <Field label="Time"><input type="time" required value={wish.time} onChange={(e) => change({ time: e.target.value })} className={INPUT} /></Field>
            </div>
          )}
        </div>
        <div className="flex items-start justify-between gap-4">
          <p className="text-sm">
            <span className="font-medium">Do it later if it was missed</span>
            <span className="block text-slate-500 dark:text-slate-400">When PaneChorus was closed at that time, or the computer was off.</span>
          </p>
          <Toggle label="Do it later if it was missed" checked={wish.catchUp} onChange={(catchUp) => change({ catchUp })} />
        </div>
        {problem && <p role="alert" className="rounded-xl bg-rose-50 dark:bg-rose-950/40 px-3.5 py-2.5 text-sm text-rose-900 dark:text-rose-200">{problem}</p>}
        <Button type="submit" variant="primary" className="w-full !h-12 !text-base" disabled={busy || gone || !wish.task.trim() || (wish.repeat === 'days' && !wish.days.length)}>
          {busy ? <Loader2 className="h-5 w-5 animate-spin" /> : <CalendarClock className="h-5 w-5" />} Save
        </Button>
        {wish.repeat === 'days' && !wish.days.length && <p role="status" className="text-sm text-amber-800 dark:text-amber-200">Choose at least one day.</p>}
      </form>
    </Drawer>
  );
}
