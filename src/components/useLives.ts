import { useEffect, useRef, useState, type RefObject } from 'react';
import { still } from './Buddy';

export type Act = 'rest' | 'walk' | 'hop' | 'nap' | 'play' | 'eat';
/** Where a pet is, in pixels from its name, and what it is up to while its agent has nothing to do. */
export interface Life { x: number; act: Act; ms: number; steps: number; right: boolean }
export interface Treat { x: number; y: number; id: number }

const HOME: Life = { x: 0, act: 'rest', ms: 0, steps: 1, right: false };
const SPEED = 46; // pixels per second
const some = (from: number, to: number) => from + Math.random() * (to - from);

/**
 * The free time of the pets in the meadow. One timer decides twice a second who strolls, hops, naps or plays; the walking
 * itself is a CSS transition. A pet whose agent gets work runs home, and nobody moves when animations are off.
 */
export function useLives(field: RefObject<HTMLElement | null>, pets: { id: string; free: boolean }[]) {
  const [lives, setLives] = useState<Record<string, Life>>({});
  const [treat, setTreat] = useState<Treat | null>(null);
  const now = useRef(lives);
  const plan = useRef<Record<string, { until: number; next?: { act: Act; ms: number }; held?: boolean }>>({});
  const all = useRef(pets);
  all.current = pets;

  const spot = (id: string) => field.current?.querySelector<HTMLElement>(`[data-pet="${CSS.escape(id)}"]`);
  /** The middle of a pet's home, from the left edge of the meadow. */
  const home = (id: string) => {
    const place = spot(id)?.parentElement?.getBoundingClientRect();
    return place ? { x: place.left + place.width / 2 - field.current!.getBoundingClientRect().left, y: place.top } : null;
  };
  const set = (id: string, life: Partial<Life>) => {
    now.current = { ...now.current, [id]: { ...(now.current[id] ?? HOME), ...life } };
    setLives(now.current);
  };
  const be = (id: string, act: Act, ms: number) => {
    set(id, { act });
    plan.current[id] = { until: Date.now() + ms };
  };
  const walk = (id: string, x: number, next: { act: Act; ms: number }, speed = SPEED) => {
    const way = x - (now.current[id] ?? HOME).x;
    if (Math.abs(way) < 6) return be(id, next.act, next.ms);
    const ms = Math.round((Math.abs(way) / speed) * 1000);
    set(id, { x, act: 'walk', ms, steps: Math.max(1, Math.round(Math.abs(way) / 3)), right: way > 0 });
    plan.current[id] = { until: Date.now() + ms, next };
  };

  useEffect(() => {
    const timer = window.setInterval(() => {
      const width = field.current?.clientWidth;
      if (document.hidden || !width) return;
      if (still()) {
        if (Object.keys(now.current).length) setLives((now.current = {}));
        return;
      }
      const time = Date.now();
      const idle: string[] = [];
      for (const { id, free } of all.current) {
        const mine = (plan.current[id] ??= { until: time + some(1000, 6000) });
        const life = now.current[id] ?? HOME;
        if (!free) {
          if (life.x) walk(id, 0, { act: 'rest', ms: 500 }, SPEED * 2.4);
          else if (life.act !== 'rest' && time >= mine.until) be(id, 'rest', 500);
        } else if (!mine.held && time >= mine.until) {
          if (mine.next) be(id, mine.next.act, mine.next.ms);
          else idle.push(id);
        }
      }
      const reach = Math.min(170, width / 6);
      for (const id of idle) {
        if (time < plan.current[id].until) continue; // somebody just asked it to play
        const luck = Math.random();
        const here = home(id);
        if (!here) continue;
        const friend = luck < 0.25 && idle.find((other) => other !== id && time >= plan.current[other].until && home(other)?.y === here.y && Math.abs(home(other)!.x - here.x) < reach * 2);
        if (friend) {
          const there = home(friend)!;
          const middle = (here.x + there.x) / 2;
          const side = here.x < there.x ? -1 : 1;
          walk(id, middle + side * 38 - here.x, { act: 'play', ms: 3200 });
          walk(friend, middle - side * 38 - there.x, { act: 'play', ms: 3200 });
        } else if (luck < 0.7) {
          const to = some(Math.max(-reach, 44 - here.x), Math.min(reach, width - 44 - here.x));
          walk(id, Math.round(to / 3) * 3, { act: 'rest', ms: some(1500, 5000) });
        } else if (luck < 0.8) be(id, 'hop', 1000);
        else if (luck < 0.88) be(id, 'nap', some(7000, 13000));
        else be(id, 'rest', some(2000, 5000));
      }
    }, 500);
    return () => window.clearInterval(timer);
    // The refs hold everything that changes.
  }, []);

  /** It stops where it is while the mouse is on it. */
  const hold = (id: string, on: boolean) => {
    const place = spot(id);
    if (!place || !all.current.find((p) => p.id === id)?.free) return;
    if (on) set(id, { x: Math.round(new DOMMatrix(getComputedStyle(place).transform).m41), act: 'rest', ms: 0, steps: 1 });
    plan.current[id] = { until: Date.now() + 1500, held: on };
  };

  /** A treat in the grass: the nearest free pet comes running. */
  const drop = (clientX: number) => {
    const edge = field.current?.getBoundingClientRect();
    if (!edge || still()) return;
    const x = Math.min(Math.max(clientX - edge.left, 40), edge.width - 40);
    const [near] = all.current
      .flatMap(({ id, free }) => { const at = home(id); return free && at ? [{ id, at, far: Math.abs(at.x + (now.current[id]?.x ?? 0) - x) }] : []; })
      .sort((a, b) => a.far - b.far);
    if (!near) return;
    const id = Date.now();
    setTreat({ x, y: near.at.y - edge.top + (spot(near.id)?.offsetHeight ?? 78) - 14, id });
    const to = x - near.at.x + (x > near.at.x + (now.current[near.id]?.x ?? 0) ? -26 : 26);
    walk(near.id, to, { act: 'eat', ms: 1800 }, SPEED * 3);
    window.setTimeout(() => {
      setTreat((t) => (t?.id === id ? null : t));
      if (now.current[near.id]?.act === 'eat') be(near.id, 'hop', 1000);
    }, plan.current[near.id].until - Date.now() + 1500);
  };

  return { lives, treat, hold, drop };
}
