import type { ReactNode } from 'react';

/** The home of the pets. Everything is drawn from a few squares, so it is sharp at every size and weighs next to nothing. */
const WIDTH = 240;
const HEIGHT = 40;

/** One hill as a single shape with steps of whole pixels. */
function hill(height: (x: number) => number) {
  let path = `M0 ${HEIGHT}`;
  for (let x = 0; x < WIDTH; x += 2) path += `V${HEIGHT - Math.round(height(x))}h2`;
  return `${path}V${HEIGHT}Z`;
}
const FAR = hill((x) => 14 + 5 * Math.sin(x / 21) + 2 * Math.sin(x / 8));
const NEAR = hill((x) => 8 + 3 * Math.sin(x / 15 + 2) + 1.5 * Math.sin(x / 6));

type Runs = [number, number, number, number?][];
const Squares = ({ at, x = 0, y = 0, fill }: { at: Runs; x?: number; y?: number; fill: string }) => (
  <g fill={fill}>{at.map(([left, top, width, height = 1], i) => <rect key={i} x={x + left} y={y + top} width={width} height={height} />)}</g>
);

const CLOUD: Runs = [[3, 0, 5], [1, 1, 10], [0, 2, 14]];
const CROWN: Runs = [[2, 0, 4], [1, 1, 6], [0, 2, 8, 3], [1, 5, 6]];
const Tree = ({ x, y }: { x: number; y: number }) => (
  <>
    <Squares at={[[3, 6, 2, 4]]} x={x} y={y} fill="var(--trunk)" />
    <Squares at={CROWN} x={x} y={y} fill="var(--leaf)" />
    <Squares at={[[2, 1, 2], [1, 2, 2], [4, 3, 1]]} x={x} y={y} fill="var(--leaf-light)" />
  </>
);

function Cottage({ x, y }: { x: number; y: number }) {
  return (
    <>
      <Squares at={[[12, 0, 2, 4]]} x={x} y={y} fill="var(--trunk)" />
      <Squares at={[[5, 0, 6], [4, 1, 8], [3, 2, 10], [2, 3, 12], [1, 4, 14]]} x={x} y={y} fill="var(--roof)" />
      <Squares at={[[2, 5, 12, 7]]} x={x} y={y} fill="var(--wall)" />
      <Squares at={[[4, 7, 3, 2], [10, 6, 2, 2]]} x={x} y={y} fill="var(--window)" />
      <Squares at={[[8, 9, 3, 3]]} x={x} y={y} fill="var(--trunk)" />
      <g className="smoke"><Squares at={[[12, -3, 2, 2], [14, -6, 1]]} x={x} y={y} fill="var(--cloud)" /></g>
    </>
  );
}

export function Meadow({ title, children }: { title: string; children: ReactNode }) {
  const hour = new Date().getHours();
  const time = hour < 6 || hour >= 21 ? 'night' : hour < 8 || hour >= 18 ? 'evening' : 'day';
  const hello = hour < 5 || hour >= 18 ? 'Good evening!' : hour < 12 ? 'Good morning!' : 'Good afternoon!';
  return (
    <div className="meadow relative overflow-hidden" data-time={time}>
      <svg
        aria-hidden="true" viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="xMidYMax slice" shapeRendering="crispEdges"
        className="block h-44 w-full"
      >
        <Squares at={[[1, 0, 5], [0, 1, 7, 5], [1, 6, 5]]} x={182} y={7} fill="var(--sun)" />
        <g className="stars" fill="#fff8dc">
          {[[98, 9], [118, 5], [139, 12], [160, 6], [203, 10], [222, 5], [150, 18]].map(([x, y]) => <rect key={x} x={x} y={y} width={1} height={1} />)}
        </g>
        <g className="drift max-sm:hidden"><Squares at={CLOUD} x={112} y={8} fill="var(--cloud)" /><Squares at={CLOUD} x={206} y={14} fill="var(--cloud)" /></g>
        <path d={FAR} fill="var(--hill)" />
        <Tree x={36} y={18} /><Tree x={47} y={20} /><Tree x={203} y={20} />
        <Cottage x={150} y={20} />
        <path d={NEAR} fill="var(--grass)" />
        <Tree x={8} y={22} /><Tree x={224} y={23} />
      </svg>
      <p className="hello absolute left-5 top-4 right-5 sm:left-6 sm:top-5 text-sm font-semibold">{hello}</p>
      <h2 className="hello absolute left-5 top-9 right-5 sm:left-6 sm:top-10 text-2xl font-extrabold">{title}</h2>
      <div className="relative -mt-6 px-4 pb-5">{children}</div>
    </div>
  );
}
