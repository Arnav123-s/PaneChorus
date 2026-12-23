/** A pet in the meadow: the middle of its home, and how far it is from there now and at the end of its walk. */
export interface Place { home: number; y: number; at: number; to: number }

/** Between the middles of two pets, so that they never cover each other. */
export const APART = 62;
const EDGE = 40;

/**
 * How far a pet may go from its home, to the left and to the right. It stays inside the meadow and keeps clear of everything
 * between the home of a neighbour and where that neighbour is, so the neighbour can always go home, too.
 */
export function roomFor(me: Place, others: Place[], width: number): [number, number] {
  let from = Math.min(EDGE - me.home, 0);
  let to = Math.max(width - EDGE - me.home, 0);
  for (const other of others) {
    if (other.y !== me.y) continue;
    const ways = [0, other.at, other.to].map((way) => other.home + way - me.home);
    if (other.home < me.home) from = Math.max(from, Math.min(Math.max(...ways) + APART, 0));
    else to = Math.min(to, Math.max(Math.min(...ways) - APART, 0));
  }
  return [from, to];
}

/** After the window got smaller, somebody may stand outside or on top of another. */
export function misplaced(places: Place[], width: number) {
  return places.some((me, n) => {
    const x = me.home + me.to;
    return (me.to !== 0 && (x < EDGE - 1 || x > width - EDGE + 1))
      || places.slice(n + 1).some((other) => other.y === me.y && (me.to !== 0 || other.to !== 0) && Math.abs(other.home + other.to - x) < APART - 1);
  });
}
