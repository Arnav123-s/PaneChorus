import { Check } from 'lucide-react';
import { LOOKS, type Look } from '../looks';
import { Buddy } from './Buddy';
import { INPUT } from './ui';
import { Card, Field, Toggle } from './ui';

const PETS = ['cat', 'bunny', 'penguin', 'frog', 'dog', 'robot', 'penguin'];

export function LookPicker({ look, dark, change }: { look: Look; dark: boolean; change: (part: Partial<Look>) => void }) {
  return (
    <Card title="How it looks" hint="Pick what you like to look at. It changes right away, in this window.">
      <div role="radiogroup" aria-label="Theme" className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        {LOOKS.map(([id, label, says], i) => (
          <label
            key={id} data-look={id}
            className={`relative cursor-pointer overflow-hidden rounded-2xl border-2 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 transition hover:-translate-y-0.5 hover:shadow-md has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-brand ${
              look.theme === id ? 'border-brand dark:border-brand-soft' : 'border-slate-200 dark:border-slate-700'
            }`}
          >
            <input type="radio" name="look" className="sr-only" checked={look.theme === id} onChange={() => change({ theme: id })} />
            <span className="meadow relative block h-20" data-look={id} data-time={dark ? 'night' : look.time === 'clock' ? 'day' : look.time}>
              <svg aria-hidden="true" viewBox="0 0 80 40" preserveAspectRatio="xMidYMax slice" shapeRendering="crispEdges" className="absolute inset-0 h-full w-full">
                {[1, 2, 3, 4, 5].map((band) => <rect key={band} y={band * 5 - 5} width={80} height={20} fill={`var(--s${band})`} />)}
                <path d="M62 4h5v1h1v5h-1v1h-5v-1h-1v-5h1z" fill="var(--sun)" />
                <path d="M0 20h8v-2h12v-2h16v2h10v3h12v-2h22v21H0z" fill="var(--mid)" />
                <path d="M0 26h14v-2h20v2h16v-1h18v2h12v13H0z" fill="var(--hill)" />
                <path d="M0 30h30v-1h24v1h26v10H0z" fill="var(--grass)" />
                <path d="M9 14h6v2h2v6h-2v1h-6v-1h-2v-6h2z" fill="var(--leaf)" /><path d="M9 14h4v2h-2v3h-3v-3h1z" fill="var(--leaf-light)" /><path d="M11 23h2v5h-2z" fill="var(--trunk)" />
                <path d="M64 18h7v2h2v5h-2v1h-7v-1h-2v-5h2z" fill="var(--blossom)" /><path d="M64 18h4v2h-2v2h-3v-2h1z" fill="var(--blossom-light)" /><path d="M67 26h2v5h-2z" fill="var(--trunk)" />
              </svg>
              <span className="absolute inset-x-0 bottom-1 grid justify-center"><Buddy pet={PETS[i]} color="var(--color-brand)" size={36} /></span>
            </span>
            <span className="block px-3 py-2">
              <span className="flex items-center justify-between gap-1 text-sm font-semibold">{label}{look.theme === id && <Check className="h-4 w-4 shrink-0" />}</span>
              <span className="block text-xs text-slate-500 dark:text-slate-400">{says}</span>
            </span>
          </label>
        ))}
      </div>
      <div className="mt-4 grid gap-4 sm:grid-cols-3">
        <Field label="Light or dark">
          <select value={look.light} onChange={(e) => change({ light: e.target.value as Look['light'] })} className={INPUT}>
            <option value="light">Light</option><option value="dark">Dark</option><option value="auto">Like this computer</option>
          </select>
        </Field>
        <Field label="Text size">
          <select value={look.text} onChange={(e) => change({ text: e.target.value as Look['text'] })} className={INPUT}>
            <option value="normal">Normal</option><option value="large">Large</option><option value="larger">Larger</option>
          </select>
        </Field>
        <Field label="Time of day in the meadow">
          <select value={look.time} onChange={(e) => change({ time: e.target.value as Look['time'] })} className={INPUT}>
            <option value="clock">Follows the clock</option><option value="day">Always day</option><option value="evening">Always evening</option><option value="night">Always night</option>
          </select>
        </Field>
      </div>
      <div className="mt-4 flex items-center justify-between gap-4 text-sm">
        <div>
          <p className="font-medium">Playful animations</p>
          <p className="mt-0.5 text-slate-500 dark:text-slate-400">The pets, the meadow and other small movements in this window.</p>
        </div>
        <Toggle label="Playful animations" checked={!look.calm} onChange={(on) => change({ calm: !on })} />
      </div>
    </Card>
  );
}
