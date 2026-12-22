import { createContext, useContext, useEffect, useRef, useState, type CSSProperties } from 'react';
import shapes from '../../backend/panechorus/pets.json';
import { createPortal } from 'react-dom';
import { doingNow, isActive, moodSays, plainSummary, PROVIDER_LABELS, type Mood } from '../labels';
import type { AgentProfile, AgentTask, StudioState } from '../types';

type Pet = Omit<typeof shapes.pets.cat, 'tail' | 'dark' | 'light'> & { tail: number[][][]; dark: number[][]; light: number[][] };
const PETS = shapes.pets as Record<string, Pet>;
export const PET_LABELS = Object.entries(PETS).map(([id, pet]) => [id, pet.label] as const);

/** What the pets know: who they are and what their agent does. */
export const Team = createContext<Pick<StudioState, 'agents' | 'tasks'>>({ agents: [], tasks: [] });

function Pixels({ at, fill, className, dx = 0, dy = 0 }: { at: number[][]; fill?: string; className?: string; dx?: number; dy?: number }) {
  return (
    <g fill={fill} className={className}>
      {at.map(([x, y, width]) => (
        <rect key={`${x} ${y}`} x={x + dx} y={y + dy} width={width} height={1} />
      ))}
    </g>
  );
}

const still = () => document.documentElement.classList.contains('calm') || window.matchMedia('(prefers-reduced-motion: reduce)').matches;

/** One listener for all cats: each looks to the corner where the mouse is. */
const watchers = new Set<(x: number, y: number) => void>();
let last = 0;
function moved(event: PointerEvent) {
  if (event.timeStamp - last < 80 || still()) return;
  last = event.timeStamp;
  for (const tell of watchers) tell(event.clientX, event.clientY);
}

/** The pixel pet of an agent, the same one that brings its questions to your mouse. Its mood is what the agent really does. */
export function Buddy({ color, mood = 'idle', size = 48, name, agentId, pet }: {
  color: string; mood?: Mood; size?: number; name?: string; agentId?: string; pet?: string;
}) {
  const { agents, tasks } = useContext(Team);
  const agent = agents.find((a) => a.id === agentId);
  const its = PETS[pet ?? agent?.pet ?? 'cat'] ?? PETS.cat;
  const [left, right, top] = its.eyes;
  const box = useRef<HTMLSpanElement>(null);
  const [look, setLook] = useState([0, 0]);
  const [near, setNear] = useState(false);
  const [petted, setPetted] = useState(0);

  useEffect(() => {
    const tell = (x: number, y: number) => {
      const place = box.current?.getBoundingClientRect();
      if (!place) return;
      const next = [x > place.left + place.width / 2 ? 1 : 0, y > place.top + place.height / 2 ? 1 : 0];
      setLook((now) => (now[0] === next[0] && now[1] === next[1] ? now : next));
    };
    watchers.add(tell);
    if (watchers.size === 1) window.addEventListener('pointermove', moved, { passive: true });
    return () => {
      watchers.delete(tell);
      if (!watchers.size) window.removeEventListener('pointermove', moved);
    };
  }, []);

  useEffect(() => {
    if (!petted) return;
    const timer = window.setTimeout(() => setPetted(0), 900);
    return () => window.clearTimeout(timer);
  }, [petted]);

  // Whole pixels only, else the squares come out uneven.
  const pixel = Math.max(1, Math.round(size / 16));
  const asleep = (mood === 'sleeping' || mood === 'away') && !near;
  const pleased = mood === 'happy' || petted > 0;
  const [dx, dy] = mood === 'thinking' ? [1, 0] : mood === 'working' ? [look[0], 1] : mood === 'sad' ? [0, 1] : look;

  return (
    <span
      ref={box}
      className={`buddy buddy-${mood} ${petted ? 'buddy-petted' : ''} relative inline-block shrink-0`}
      style={{ '--px': `${pixel}px` } as CSSProperties}
      role={name ? 'img' : undefined}
      aria-label={name ? `${name}: ${moodSays[mood]}` : undefined}
      aria-hidden={name ? undefined : true}
      onPointerEnter={() => setNear(true)}
      onPointerLeave={() => setNear(false)}
      onPointerDown={() => !still() && setPetted((n) => n + 1)}
    >
      <svg viewBox="0 0 16 12" width={16 * pixel} height={12 * pixel} shapeRendering="crispEdges" className="block overflow-visible">
        <g key={petted} className="buddy-all" opacity={mood === 'away' ? 0.5 : 1}>
          <Pixels at={its.tail[0]} fill={color} className="flip-a" />
          <Pixels at={its.tail[1]} fill={color} className="flip-b" />
          {mood === 'asking' && (
            <>
              <Pixels at={shapes.paw[0]} fill={color} className="flip-a fast" />
              <Pixels at={shapes.paw[1]} fill={color} className="flip-b fast" />
            </>
          )}
          <Pixels at={its.body} fill={color} />
          <Pixels at={shapes.feet[0]} fill={color} />
          <Pixels at={its.dark} fill="rgb(0 0 0 / 0.28)" />
          <Pixels at={its.light} fill="rgb(255 255 255 / 0.65)" />
          {pleased ? (
            <Pixels at={[left, right + 1].flatMap((x) => [[x, top, 1], [x - 1, top + 1, 1], [x + 1, top + 1, 1]])} fill="white" />
          ) : asleep ? (
            <Pixels at={[[left, top + 1, 2], [right, top + 1, 2]]} fill="white" />
          ) : (
            <>
              <Pixels at={[left, right].flatMap((x) => [[x, top, 2], [x, top + 1, 2]])} fill="white" />
              <Pixels at={[[left, top, 1], [right, top, 1]]} dx={dx} dy={dy} fill="#0f172a" />
              <Pixels at={[[left, top, 2], [right, top, 2]]} fill={color} className="buddy-blink" />
            </>
          )}
          <Pixels at={its.nose} fill={its.noseColor} />
          {mood === 'talking' && <Pixels at={[[7, 7, 2]]} fill="#0f172a" className="flip-a fast" />}
          {mood === 'sad' && <Pixels at={[[left, top + 2, 1]]} fill="#7dd3fc" className="buddy-tear" />}
          {mood === 'working' && (
            <>
              <Pixels at={shapes.laptop} fill="#94a3b8" />
              <Pixels at={[[7, 9, 2]]} fill="white" className="flip-a fast" />
              <Pixels at={[[3, 10, 1], [12, 9, 1]]} fill={color} className="flip-a tap" />
              <Pixels at={[[3, 9, 1], [12, 10, 1]]} fill={color} className="flip-b tap" />
            </>
          )}
        </g>
        {petted > 0 && (
          <g key={`heart ${petted}`} className="buddy-heart">
            <Pixels at={shapes.heart} dx={6} dy={-5} fill="#fb7185" />
          </g>
        )}
      </svg>
      {near && agent && box.current && <Summary agent={agent} agents={agents} tasks={tasks} at={box.current.getBoundingClientRect()} />}
      {petted > 0 && (
        <span aria-hidden="true" className="pop-in absolute left-full top-0 z-10 ml-1 border border-slate-300 dark:border-slate-500 bg-white dark:bg-slate-700 px-1 font-mono text-[11px] leading-4 text-slate-700 dark:text-slate-100">
          {its.says}!
        </span>
      )}
      {(mood === 'thinking' || mood === 'talking') && (
        <span className="absolute -top-2 -right-1.5 flex gap-0.5 border border-slate-300 dark:border-slate-500 bg-white dark:bg-slate-700 px-1 py-0.5">
          {[0, 1, 2].map((i) => (
            <i key={i} className="buddy-dot h-[3px] w-[3px] bg-slate-500 dark:bg-slate-200" style={{ animationDelay: `${i * 0.25}s` }} />
          ))}
        </span>
      )}
      {mood === 'asking' && (
        <span className="absolute -top-2 -right-1.5 h-4.5 w-4 bg-amber-400 text-slate-900 font-mono text-xs font-bold grid place-items-center">?</span>
      )}
      {asleep && mood === 'sleeping' && <span className="buddy-z absolute -top-2.5 right-0 font-mono text-xs font-bold text-slate-500 dark:text-slate-300">z</span>}
      {mood === 'happy' &&
        ['#0067C0', '#F59E0B', '#10B981', '#BE123C', '#4F46E5', '#F59E0B'].map((c, i) => (
          <i key={i} className="buddy-spark" style={{ backgroundColor: c, '--turn': `${i * 60 - 150}deg` } as CSSProperties} />
        ))}
    </span>
  );
}

/** Shown while the mouse is on a pet: in short, what its agent does, for whom and with whom. */
function Summary({ agent, agents, tasks, at }: { agent: AgentProfile; agents: AgentProfile[]; tasks: AgentTask[]; at: DOMRect }) {
  const mine = tasks.filter((t) => t.agentId === agent.id);
  const task = mine.filter(isActive).at(-1) ?? mine.at(-1);
  const active = task && isActive(task);
  const partners = agents.filter((a) => task?.partners.includes(a.id)).map((a) => a.name);
  const done = task?.steps.filter((s) => s.status === 'completed').length ?? 0;
  const above = at.bottom + 190 > window.innerHeight;
  return createPortal(
    <div
      className="pop-in pointer-events-none fixed z-50 w-72 rounded-2xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-4 text-left text-sm text-slate-900 dark:text-slate-100 shadow-xl"
      style={{ left: Math.max(8, Math.min(at.left, window.innerWidth - 296)), ...(above ? { bottom: window.innerHeight - at.top + 10 } : { top: at.bottom + 10 }) }}
    >
      <p className="font-semibold">{agent.name}</p>
      <p className="text-xs text-slate-500 dark:text-slate-400 truncate">
        {PROVIDER_LABELS[agent.provider]}{agent.model !== 'default' && ` · ${agent.model}`}
      </p>
      {task ? (
        <>
          <p className="mt-2 line-clamp-2">{task.task}</p>
          <p className={`mt-1 font-medium line-clamp-2 ${active ? 'text-brand dark:text-brand-soft' : ''}`}>
            {active ? doingNow(task) : plainSummary(task) || 'Finished'}
          </p>
          <p className="mt-2 text-xs text-slate-600 dark:text-slate-300">
            {done === 1 ? '1 step done' : `${done} steps done`} · {partners.length ? `together with ${partners.join(', ')}` : active ? 'on its own' : 'ready for the next task'}
          </p>
        </>
      ) : (
        <p className="mt-2">{agent.paused ? 'Taking a nap until you wake it.' : agent.lastStatus === 'ready' ? 'Ready when you are.' : agent.lastMessage || 'Not connected yet.'}</p>
      )}
    </div>,
    document.body,
  );
}

export function PetPicker({ value, color, onChange }: { value: string; color: string; onChange: (pet: string) => void }) {
  return (
    <div role="radiogroup" aria-label="Pet" className="flex flex-wrap gap-2">
      {PET_LABELS.map(([id, label]) => (
        <label
          key={id}
          className={`flex w-20 cursor-pointer flex-col items-center gap-1.5 rounded-xl border-2 pt-3 pb-1.5 text-xs font-medium transition has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-brand ${
            value === id ? 'border-brand bg-brand/10' : 'border-slate-200 dark:border-slate-700 hover:border-slate-400'
          }`}
        >
          <input type="radio" name="pet" className="sr-only" checked={value === id} onChange={() => onChange(id)} />
          <Buddy pet={id} color={color} size={48} />
          {label}
        </label>
      ))}
    </div>
  );
}
