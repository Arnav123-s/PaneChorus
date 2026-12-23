import { createContext, useContext, useEffect, useRef, useState, type CSSProperties } from 'react';
import shapes from '../../backend/panechorus/pets.json';
import { createPortal } from 'react-dom';
import { CURSOR_PALETTE, doingNow, isActive, moodSays, plainSummary, originOf, rarest, type Mood } from '../labels';
import type { AgentProfile, AgentTask, StudioState } from '../types';
import type { Life } from './useLives';

interface Sprite { x: number; y: number; rows: string[] }
interface Pet { label: string; says: string; eyes: number[]; feet: string; eye: string; mouth: number; colors: Record<string, string>; body: string[]; tail: Sprite[] }
const PETS = shapes.pets as unknown as Record<string, Pet>;
const SHARED = shapes.colors as Record<string, string>;
const [WIDE, HIGH] = shapes.size;
export const PET_LABELS = Object.entries(PETS).map(([id, pet]) => [id, pet.label] as const);

/** What the pets know: who they are and what their agent does. */
export const Team = createContext<Pick<StudioState, 'agents' | 'tasks'>>({ agents: [], tasks: [] });

/** One path per letter, so a whole pet is about ten shapes instead of five hundred squares. */
const drawn = new Map<string[], [string, string][]>();
function paths(rows: string[]) {
  const known = drawn.get(rows);
  if (known) return known;
  const found: Record<string, string> = {};
  rows.forEach((row, y) => {
    for (const run of row.matchAll(/([^.])\1*/g)) found[run[1]] = `${found[run[1]] ?? ''}M${run.index} ${y}h${run[0].length}v1h-${run[0].length}z`;
  });
  drawn.set(rows, Object.entries(found));
  return drawn.get(rows)!;
}

function Picture({ of, paint, className }: { of: Sprite; paint: (letter: string) => string; className?: string }) {
  return (
    <g className={className} transform={of.x || of.y ? `translate(${of.x} ${of.y})` : undefined}>
      {paths(of.rows).map(([letter, d]) => <path key={letter} d={d} fill={paint(letter)} />)}
    </g>
  );
}

/** Single squares: [x, y, width, height]. */
function Pixels({ at, fill, className, dx = 0, dy = 0 }: { at: number[][]; fill?: string; className?: string; dx?: number; dy?: number }) {
  return (
    <g fill={fill} className={className}>
      {at.map(([x, y, width, height = 1]) => <rect key={`${x} ${y}`} x={x + dx} y={y + dy} width={width} height={height} />)}
    </g>
  );
}

export const still = () => document.documentElement.classList.contains('calm') || window.matchMedia('(prefers-reduced-motion: reduce)').matches;

/** One listener for all cats: each looks to where the mouse is. */
const watchers = new Set<(x: number, y: number) => void>();
let last = 0;
function moved(event: PointerEvent) {
  if (event.timeStamp - last < 80 || still()) return;
  last = event.timeStamp;
  for (const tell of watchers) tell(event.clientX, event.clientY);
}

/** The pixel pet of an agent, the same one that brings its questions to your mouse. Its mood is what the agent really does. */
export function Buddy({ color, mood = 'idle', size = 48, name, agentId, pet, life }: {
  color: string; mood?: Mood; size?: number; name?: string; agentId?: string; pet?: string; life?: Life;
}) {
  const { agents, tasks } = useContext(Team);
  const agent = agents.find((a) => a.id === agentId);
  const its = PETS[pet ?? agent?.pet ?? 'cat'] ?? PETS.cat;
  const [left, right, top] = its.eyes;
  const paint = (letter: string) =>
    letter === 'r' ? color : letter === 'R' ? `color-mix(in srgb, ${color} 72%, black)` : its.colors[letter === 'f' ? its.feet : letter] ?? SHARED[letter];
  const box = useRef<HTMLSpanElement>(null);
  const [look, setLook] = useState([0, 0]);
  const [near, setNear] = useState(false);
  const [petted, setPetted] = useState(0);
  const clicks = useRef(0);

  useEffect(() => {
    const tell = (x: number, y: number) => {
      const place = box.current?.getBoundingClientRect();
      if (!place) return;
      const next = [x > place.right ? 1 : x < place.left ? -1 : 0, y > place.bottom ? 1 : 0];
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
  const pixel = Math.max(1, Math.round(size / WIDE));
  // Free time is only for a pet whose agent has nothing to do.
  const act = mood === 'idle' ? life?.act ?? 'rest' : 'rest';
  const asleep = (mood === 'sleeping' || mood === 'away' || act === 'nap') && !near;
  const pleased = mood === 'happy' || petted > 0 || act === 'play' || act === 'hop' || act === 'eat';
  const walks = act === 'walk';
  const waves = mood === 'asking' || (near && mood === 'idle' && !petted && !walks);
  const turned = mood === 'idle' && life?.right === true;
  const [dx, dy] = walks ? [-1, 0] : turned ? [-look[0], look[1]] : mood === 'thinking' ? [1, -1] : mood === 'working' ? [look[0], 1] : mood === 'sad' ? [0, 1] : look;

  return (
    <span
      ref={box}
      className={`buddy buddy-${mood} ${petted ? `buddy-petted buddy-trick-${petted % 3}` : ''} buddy-${asleep ? 'nap' : act} relative inline-block shrink-0 *:pointer-events-none`} // the parts change while it is pressed, and then the browser sees no click
      style={{ '--px': `${pixel}px` } as CSSProperties}
      role={name ? 'img' : undefined}
      aria-label={name ? `${name}: ${moodSays[mood]}` : undefined}
      aria-hidden={name ? undefined : true}
      onPointerEnter={() => setNear(true)}
      onPointerLeave={() => setNear(false)}
      onPointerDown={() => !still() && setPetted((clicks.current += 1))}
    >
      <svg viewBox={`0 0 ${WIDE} ${HIGH}`} width={WIDE * pixel} height={HIGH * pixel} shapeRendering="crispEdges" className="block overflow-visible" style={turned ? { transform: 'scaleX(-1)' } : undefined}>
        <g key={petted} className="buddy-all" opacity={mood === 'away' ? 0.55 : 1}>
          <g className="buddy-breath">
          <Picture of={its.tail[0]} paint={paint} className="flip-a" />
          <Picture of={its.tail[1]} paint={paint} className="flip-b" />
          {waves && (
            <>
              <Picture of={shapes.paw[0]} paint={paint} className="flip-a fast" />
              <Picture of={shapes.paw[1]} paint={paint} className="flip-b fast" />
            </>
          )}
          <Picture of={{ x: 0, y: 0, rows: its.body }} paint={paint} />
          {pleased ? (
            <Pixels at={[left, right].flatMap((x) => [[x - 1, top + 2, 1], [x, top + 1, 1], [x + 1, top, 1], [x + 2, top + 1, 1], [x + 3, top + 2, 1]])} fill={its.eye} />
          ) : asleep ? (
            <Pixels at={[left, right].flatMap((x) => [[x - 1, top + 2, 1], [x, top + 3, 3], [x + 3, top + 2, 1]])} fill={its.eye} />
          ) : (
            <>
              <g className="buddy-open">
                <Pixels at={[left, right].map((x) => [x, top, 3, 4])} dx={dx} dy={dy} fill={its.eye} />
                <Pixels at={[left, right].map((x) => [x, top, 1, 2])} dx={dx} dy={dy} fill="white" />
                <Pixels at={[left, right].map((x) => [x + 2, top + 3, 1])} dx={dx} dy={dy} fill="rgb(255 255 255 / 0.35)" />
              </g>
              <Pixels at={[left, right].map((x) => [x, top + 2, 3])} fill={its.eye} className="buddy-blink" />
            </>
          )}
          {(mood === 'talking' || act === 'eat') && <Pixels at={[[11, its.mouth, 2, 2]]} fill={its.eye} className="flip-a fast" />}
          {mood === 'sad' && <Pixels at={[[left, top + 4, 1, 2]]} fill="#8fd0e0" className="buddy-tear" />}
          </g>
          {walks ? (
            <>
              <Picture of={shapes.feet[1]} paint={paint} className="flip-a fast" />
              <Picture of={shapes.feet[2]} paint={paint} className="flip-b fast" />
            </>
          ) : (
            <Picture of={shapes.feet[0]} paint={paint} />
          )}
          {mood === 'working' && (
            <>
              <Picture of={shapes.laptop} paint={paint} />
              <Pixels at={[[11, 21, 2, 2]]} fill="white" className="flip-a fast" />
              {[4, 17].map((x, i) => (
                <g key={x}>
                  <Picture of={{ x, y: 21 + i, rows: shapes.hand }} paint={paint} className="flip-a tap" />
                  <Picture of={{ x, y: 22 - i, rows: shapes.hand }} paint={paint} className="flip-b tap" />
                </g>
              ))}
            </>
          )}
        </g>
        {act === 'play' && <g className="buddy-heart buddy-again"><Picture of={shapes.heart} paint={paint} /></g>}
        {petted > 0 && (
          <g key={`heart ${petted}`} className="buddy-heart">
            <Picture of={shapes.heart} paint={paint} />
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
      {asleep && mood !== 'away' && <span className="buddy-z absolute -top-2.5 right-0 font-mono text-xs font-bold text-slate-500 dark:text-slate-300">z</span>}
      {mood === 'happy' &&
        ['#E9AB45', '#C4623F', '#8AAA4C', '#D98A9A', '#5E9C96', '#E9AB45'].map((c, i) => (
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
        {originOf(agent)}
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

/** For a new agent: a pet and a color that the others have least, so that nobody gets a twin. */
export const newLook = (agents: AgentProfile[]) => ({
  pet: rarest(Object.keys(PETS), agents.map((a) => a.pet ?? 'cat')),
  cursorColor: rarest(CURSOR_PALETTE, agents.map((a) => a.cursorColor)),
});

export function PetPicker({ value, color, onChange }: { value: string; color: string; onChange: (pet: string) => void }) {
  return (
    <div role="radiogroup" aria-label="Pet" className="flex flex-wrap gap-2">
      {PET_LABELS.map(([id, label]) => (
        <label
          key={id}
          className={`flex w-[5.5rem] cursor-pointer flex-col items-center gap-1.5 rounded-xl border-2 pt-3 pb-1.5 text-xs font-medium transition has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-brand ${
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

const CURSORS = shapes.cursors as unknown as {
  colors: Record<string, string>; keyboard: Sprite; styles: Record<string, Partial<Sprite> & { label: string; says: string }>;
};

/** How the agent appears on the screen while it works. The pictures come from the same file as the real ones. */
export function CursorPicker({ value, pet, color, onChange }: { value: string; pet: string; color: string; onChange: (style: string) => void }) {
  const fur = PETS[pet]?.colors ?? {};
  return (
    <div role="radiogroup" aria-label="Cursor on the screen" className="grid grid-cols-2 gap-2 sm:grid-cols-4">
      {Object.entries(CURSORS.styles).map(([id, { label, says, rows }]) => (
        <label
          key={id}
          className={`cursor-choice flex cursor-pointer flex-col items-center gap-1 rounded-xl border-2 p-2.5 text-center text-xs transition has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-brand ${
            value === id ? 'border-brand bg-brand/10' : 'border-slate-200 dark:border-slate-700 hover:border-slate-400'
          }`}
        >
          <input type="radio" name="cursor" className="sr-only" checked={value === id} onChange={() => onChange(id)} />
          <span className="cursor-try grid h-16 place-items-center">
            {rows ? (
              <svg aria-hidden="true" width={rows[0].length * 2.5} height={rows.length * 2.5} viewBox={`0 0 ${rows[0].length} ${rows.length}`} shapeRendering="crispEdges">
                <Picture of={{ x: 0, y: 0, rows }} paint={(letter) => letter === 'r' ? color : letter === 'R' ? `color-mix(in srgb, ${color} 72%, black)` : (id === 'paw' && fur[letter]) || CURSORS.colors[letter]} />
              </svg>
            ) : <Buddy pet={pet} color={color} size={48} />}
          </span>
          <span className="font-semibold">{label}</span>
          <span className="text-slate-500 dark:text-slate-400">{says}</span>
        </label>
      ))}
    </div>
  );
}
