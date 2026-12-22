import { useMemo, type CSSProperties, type ReactNode, type RefObject } from 'react';
import type { Look } from '../looks';
import type { Treat } from './useLives';

/**
 * The home of the pets. Drawn from squares of one size, with the light from the upper left like on the pets, so it is
 * sharp at every size. Everything that moves does so in small steps, which costs next to nothing.
 */
const WIDTH = 384;
const HORIZON = 62; // from here on there is only grass, behind the pets
const HEIGHT = 170;

type Heights = (x: number) => number;
/** One hill as a single shape with steps of whole pixels. */
function hill(top: Heights, from = 0) {
  let path = `M0 ${HEIGHT}`;
  for (let x = 0; x < WIDTH; x += 2) path += `V${Math.round(top(x)) + from}h2`;
  return `${path}V${HEIGHT}Z`;
}
const FAR: Heights = (x) => 38 - 7 * Math.sin(x / 37 + 1) - 4 * Math.sin(x / 13) - Math.sin(x / 5);
const MID: Heights = (x) => 46 - 4 * Math.sin(x / 29 + 4) - 2 * Math.sin(x / 11) - ((x / 2) % 4 === 1 ? 2 : (x / 2) % 4 === 3 ? 1 : 0); // the tips of a forest
const NEAR: Heights = (x) => 53 - 4 * Math.sin(x / 41 + 0.6) - 1.5 * Math.sin(x / 17);
const FRONT: Heights = (x) => HORIZON - 3 * Math.sin(x / 33 + 3) - Math.sin(x / 9);

type Runs = readonly (readonly [number, number, number, number?])[];
const path = (runs: Runs) => runs.map(([x, y, width, height = 1]) => `M${x} ${y}h${width}v${height}h-${width}z`).join('');
const Squares = ({ at, fill }: { at: Runs; fill: string }) => <path d={path(at)} fill={`var(--${fill})`} />;

/** A picture made of letters, each with its own color. */
function Drawing({ rows, colors, x, y }: { rows: string[]; colors: Record<string, string>; x: number; y: number }) {
  const parts = useMemo(() => {
    const found: Record<string, string> = {};
    rows.forEach((row, top) => {
      for (const run of row.matchAll(/([^.])\1*/g)) found[run[1]] = `${found[run[1]] ?? ''}M${run.index} ${top}h${run[0].length}v1h-${run[0].length}z`;
    });
    return Object.entries(found);
  }, [rows]);
  return <g transform={`translate(${x} ${y})`}>{parts.map(([letter, d]) => <path key={letter} d={d} fill={`var(--${colors[letter]})`} />)}</g>;
}

const TREE = [
  '.....llll.....', '...lllllbbb...', '..llllbbbbbb..', '.lllbbbllbbbd.', '.llbbbllbbbbd.', 'llbbbbbbbbbbdd', 'lbbbllbbbbbbdd', 'bbbllbbbbbbddd',
  'bbbbbbbbbllddd', '.bbbbbbblldddd', '.dbbbbbbbbdddd', '..ddbbbddddd..', '....dtTdd.....', '.....ttT......', '.....ttT......', '.....ttT......', '....tttTT.....',
];
const PINE = ['....l....', '...lbd...', '...lbd...', '..lbbbd..', '.lbbbbdd.', '...lbd...', '..lbbbd..', '.lbbbbdd.', 'lbbbbbddd', '..lbbbd..', '.lbbbbdd.', 'lbbbbbddd', '....t....', '....t....'];
const COTTAGE = [
  '.....................kkk......', '.....................kKK......', '......rrrrrrrrrrrrrrrkKKr.....', '.....rrrrrrrrrrrrrrrrkKKrr....', '....rrRrrrRrrrRrrrRrrrRrrrr...',
  '...rrrrrrrrrrrrrrrrrrrrrrrrr..', '..rrrrRrrrRrrrRrrrRrrrRrrrRrr.', '.rrrrrrrrrrrrrrrrrrrrrrrrrrrrr', 'RRRRRRRRRRRRRRRRRRRRRRRRRRRRRR', '..WWWWWWWWWWWWWWWWWWWWWWWWWW..',
  '..wwwwwwwwwwwwwwwwwwwwwwwwwW..', '..wwKKKKKKKwwwwwwwwKKKKKKKwW..', '..wwKggKggKwwKKKKwwKggKggKwW..', '..wwKggKggKwKkkkkKwKggKggKwW..', '..wwKKKKKKKwKkkkkKwKKKKKKKwW..', '..wwKggKggKwKkkkkKwKggKggKwW..',
  '..wwKKKKKKKwKkkkgKwKKKKKKKwW..', '..wpqpqqpqpwKkkkkKwpqpqqpqpW..', '..wKKKKKKKKwKkkkkKwKKKKKKKKW..', '..wwwwwwwwwwKkkkkKwwwwwwwwwW..',
];
const CLOUD: Runs = [[7, 0, 9], [4, 1, 15], [2, 2, 22], [0, 3, 28], [3, 4, 20]];
const FLOWERS = ['.p.', 'pqp', '.p.', '.s.', 'ss.'];
const TREES = { l: 'leaf-light', b: 'leaf', d: 'leaf-dark', t: 'trunk', T: 'trunk-dark' };
const BLOSSOMS = { l: 'blossom-light', b: 'blossom', d: 'leaf', t: 'trunk', T: 'trunk-dark' };
const HOUSE = { k: 'trunk', K: 'trunk-dark', r: 'roof', R: 'roof-dark', w: 'wall', W: 'wall-dark', g: 'window', p: 'petal-2', q: 'leaf-light' };

/** The same "random" places on every start. */
function scatter(count: number, top: number, seed: number) {
  let now = seed;
  const next = () => (now = (now * 1103515245 + 12345) % 2147483648) / 2147483648;
  return Array.from({ length: count }, () => [Math.floor(next() * (WIDTH - 4)), Math.floor(top + next() * (HEIGHT - top - 4))] as const);
}
const TUFTS = scatter(110, HORIZON + 4, 7);
const SHADES = scatter(80, HORIZON + 3, 23);
const BLOOMS = scatter(26, HORIZON + 6, 41);
const FLAKES = scatter(26, 0, 77);
const BANDS = [0, 12, 23, 33, 42];

export function Meadow({ title, look, field, treat, onTreat, children }: {
  title: string; look: Look; field: RefObject<HTMLDivElement | null>; treat: Treat | null; onTreat: (clientX: number) => void; children: ReactNode;
}) {
  const hour = new Date().getHours();
  const time = look.time !== 'clock' ? look.time : hour < 6 || hour >= 21 ? 'night' : hour < 8 || hour >= 18 ? 'evening' : 'day';
  const hello = hour < 5 || hour >= 18 ? 'Good evening!' : hour < 12 ? 'Good morning!' : 'Good afternoon!';
  return (
    <div
      ref={field} className="meadow relative overflow-hidden" data-look={look.theme} data-time={time}
      onClick={(e) => { if (!(e.target as Element).closest('label, button, input')) onTreat(e.clientX); }}
    >
      <svg aria-hidden="true" viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="xMidYMin slice" shapeRendering="crispEdges" className="absolute inset-0 h-full w-full">
        <defs>
          {BANDS.slice(1).map((_, i) => (
            <pattern key={i} id={`sky${i}`} width={2} height={2} patternUnits="userSpaceOnUse">
              <path d="M0 0h1v1h-1zM1 1h1v1h-1z" fill={`var(--s${i + 2})`} />
            </pattern>
          ))}
        </defs>
        {BANDS.map((y, i) => <rect key={y} y={y} width={WIDTH} height={30} fill={`var(--s${i + 1})`} />)}
        {BANDS.slice(1).map((y, i) => <rect key={y} y={y - 4} width={WIDTH} height={4} fill={`url(#sky${i})`} />)}
        <g className="stars" fill="#fff3cf">
          {[[128, 9], [152, 20], [176, 6], [199, 15], [221, 24], [244, 8], [268, 17], [338, 9], [362, 20], [214, 4], [186, 27]].map(([x, y], i) => (
            <g key={x}>
              <rect x={x} y={y} width={1} height={1} />
              {i % 4 === 0 && <path d={`M${x - 1} ${y}h3v1h-3zM${x} ${y - 1}h1v3h-1z`} opacity={0.6} className="ripple" style={{ animationDelay: `${i * 0.3}s` }} />}
            </g>
          ))}
        </g>
        <g transform="translate(296 8)">
          <g opacity={0.35}><Squares at={[[4, -3, 9], [2, -2, 13], [0, -1, 17, 2], [-1, 1, 19, 2], [-2, 3, 21, 11], [-1, 14, 19, 2], [0, 16, 17, 2], [2, 18, 13], [4, 19, 9]]} fill="halo" /></g>
          <Squares at={[[6, 2, 5], [4, 3, 9], [3, 4, 11], [2, 6, 13, 5], [3, 11, 11, 2], [4, 13, 9], [6, 14, 5]]} fill="sun" />
        </g>
        <g className="drift">
          <g className="max-sm:hidden" transform="translate(206 10)"><Squares at={CLOUD} fill="cloud" /></g>
          <g transform="translate(338 20)" opacity={0.85}><Squares at={CLOUD} fill="cloud" /></g>
          <g transform="translate(150 24)" opacity={0.6}><Squares at={CLOUD.slice(1)} fill="cloud" /></g>
        </g>

        <path d={hill(FAR)} fill="var(--far)" />
        <path d={hill(MID)} fill="var(--mid-light)" />
        <path d={hill(MID, 2)} fill="var(--mid)" />
        {[14, 24, 33, 118, 127, 204, 352, 362].map((x) => <Drawing key={x} rows={PINE} colors={TREES} x={x} y={Math.round(NEAR(x)) - 12} />)}
        <path d={hill(NEAR)} fill="var(--hill-light)" />
        <path d={hill(NEAR, 2)} fill="var(--hill)" />
        <Drawing rows={TREE} colors={TREES} x={60} y={36} />
        <Drawing rows={TREE} colors={BLOSSOMS} x={225} y={38} />
        <g className="smoke"><g transform="translate(272 27)"><Squares at={[[1, 0, 3, 2], [3, -4, 2, 2]]} fill="cloud" /></g></g>
        <Drawing rows={COTTAGE} colors={HOUSE} x={250} y={32} />
        <Drawing rows={TREE} colors={TREES} x={286} y={39} />

        <path d={hill(FRONT)} fill="var(--grass-light)" />
        <path d={hill(FRONT, 1)} fill="var(--grass)" />
        <Squares at={SHADES.map(([x, y], i) => [x, y, 5 + (i % 4) * 2])} fill="grass-dark" />
        <Squares at={TUFTS.flatMap(([x, y]): Runs => [[x, y, 1, 2], [x + 1, y + 1, 1], [x + 2, y, 1, 2]])} fill="grass-light" />
        {/* the way to the door */}
        <Squares at={[[262, 52, 5, 4], [261, 56, 6, 3], [259, 59, 7, 3], [255, 62, 9, 3], [250, 65, 11, 3], [246, 68, 12, 4]]} fill="path" />
        <Squares at={[[264, 54, 2], [261, 58, 2], [262, 61, 3], [256, 64, 3], [252, 67, 3], [248, 70, 4]]} fill="path-dark" />
        {/* a pond */}
        <g transform="translate(-52 5)">
        <Squares at={[[102, 65, 22], [97, 66, 32], [94, 67, 38, 5], [97, 72, 32], [102, 73, 22]]} fill="grass-dark" />
        <Squares at={[[103, 66, 20], [98, 67, 30], [96, 68, 34, 3], [98, 71, 30], [104, 72, 18]]} fill="water" />
        <g className="ripple"><Squares at={[[102, 68, 7], [116, 70, 8]]} fill="water-light" /></g>
        <Squares at={[[111, 69, 4], [121, 68, 3]]} fill="water-light" />
        <Squares at={[[92, 61, 1, 7], [94, 63, 1, 5], [132, 62, 1, 7]]} fill="leaf-dark" />
        <Squares at={[[92, 60, 1, 3], [132, 61, 1, 3]]} fill="trunk" />
        </g>
        {/* a fence */}
        <Squares at={[...[318, 326, 334, 342, 350, 358, 366, 374, 382].map((x) => [x, 60, 2, 8] as const), [318, 62, 66], [318, 65, 66]]} fill="trunk" />
        <Squares at={[[318, 63, 66], [318, 66, 66]]} fill="trunk-dark" />
        <Drawing rows={TREE} colors={BLOSSOMS} x={6} y={50} />
        <Drawing rows={TREE} colors={TREES} x={366} y={54} />
        {BLOOMS.map(([x, y], i) => (
          <Drawing key={i} rows={FLOWERS} colors={{ p: i % 3 ? 'petal' : 'petal-2', q: 'halo', s: 'grass-dark' }} x={x} y={y} />
        ))}
        {[[70, 44], [170, 56], [312, 50]].map(([x, y], i) => (
          <g key={x} transform={`translate(${x} ${y})`}>
            <g className={`flutter flutter-${i}`} fill={`var(--${i === 1 ? 'halo' : 'petal-2'})`}>
              <path className="flap-a" d="M0 0h2v2h-2zM3 0h2v2h-2zM1 2h1v1h-1zM3 2h1v1h-1z" /><path className="flap-b" d="M1 0h1v3h-1zM3 0h1v3h-1z" />
              <rect x={2} y={0} width={1} height={3} fill="var(--trunk-dark)" />
            </g>
          </g>
        ))}
        {[[84, 58], [140, 50], [186, 70], [232, 60], [300, 72], [344, 52], [40, 74]].map(([x, y], i) => (
          <rect key={x} x={x} y={y} width={1} height={1} fill="var(--fire)" className="fire" style={{ animationDelay: `${i * 0.7}s` }} />
        ))}
        {/* petals, leaves or snow */}
        <g className="fall" fill="var(--fall)">
          {FLAKES.map(([x, y], i) => (
            <path key={i} d={i % 3 ? 'M0 0h1v1h-1z' : 'M0 0h2v1h-2zM0 1h1v1h-1z'} style={{ '--x': `${x}px`, animationDuration: `${9 + (i % 5) * 2}s`, animationDelay: `${-(y / HEIGHT) * 9 - i * 0.7}s` } as CSSProperties} />
          ))}
        </g>
      </svg>
      <div className="relative min-h-44" style={{ aspectRatio: `${WIDTH} / ${HORIZON - 2}` }}>
        <p className="hello absolute left-5 top-4 right-5 sm:left-6 sm:top-5 text-sm font-semibold">{hello}</p>
        <h2 className="hello absolute left-5 top-9 right-5 sm:left-6 sm:top-10 text-2xl font-extrabold">{title}</h2>
      </div>
      {treat && (
        <svg key={treat.id} aria-hidden="true" viewBox="0 0 7 7" shapeRendering="crispEdges" className="treat absolute z-10 h-[21px] w-[21px]" style={{ left: treat.x - 10, top: treat.y }}>
          <path d="M1 2h5v4h-5zM0 3h7v2h-7zM2 6h3v1h-3z" fill="#c8483a" /><path d="M1 3h1v1h-1zM2 2h1v1h-1z" fill="#f0957f" /><path d="M3 0h1v2h-1z" fill="#5d3d2a" /><path d="M4 0h2v1h-2z" fill="#79a04c" />
        </svg>
      )}
      <div className="relative -mt-3 px-4 pb-6">{children}</div>
    </div>
  );
}
