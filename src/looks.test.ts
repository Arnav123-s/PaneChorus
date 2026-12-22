import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { LOOKS, readLook } from './looks.ts';

const css = readFileSync(new URL('./looks.css', import.meta.url), 'utf8');
const stored = (values: Record<string, string>) => ({ getItem: (key: string) => values[key] ?? null });

function light(hex: string) {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
const contrast = (a: string, b: string) => {
  const [low, high] = [light(a), light(b)].sort((x, y) => x - y);
  return (high + 0.05) / (low + 0.05);
};

test('every look has its colors, and its text can be read by day and in the dark', () => {
  for (const [id] of LOOKS) {
    const block = css.split(`[data-look="${id}"] {`)[1]?.split('}')[0] ?? '';
    const colors = Object.fromEntries([...block.matchAll(/--color-([\w-]+): (#\w{6})/g)].map((m) => [m[1], m[2]]));
    for (const [text, paper] of [
      ['slate-900', 'white'], ['slate-900', 'page'], ['slate-600', 'white'], ['slate-600', 'slate-100'], ['slate-500', 'white'], ['white', 'brand'], ['brand', 'white'],
      ['slate-100', 'slate-900'], ['slate-100', 'slate-950'], ['slate-300', 'slate-900'], ['slate-400', 'slate-900'], ['brand-soft', 'slate-900'],
    ]) assert.ok(contrast(colors[text], colors[paper]) >= 4.5, `${id}: ${text} on ${paper} is ${contrast(colors[text], colors[paper]).toFixed(2)}`);
    assert.ok(id === 'honey' || css.includes(`.dark .meadow[data-look="${id}"]`), `${id} has no meadow at night`);
  }
});

test('the look is remembered, also from before there were looks, and nonsense is ignored', () => {
  assert.deepEqual(readLook(stored({})), { theme: 'honey', light: 'light', text: 'normal', time: 'clock', calm: false });
  assert.equal(readLook(stored({ 'panechorus.dark': 'true' })).light, 'dark');
  assert.equal(readLook(stored({ 'panechorus.calm': 'true' })).calm, true);
  assert.equal(readLook(stored({ 'panechorus.dark': 'true', 'panechorus.look': '{"theme":"snow","light":"auto"}' })).light, 'auto');
  assert.equal(readLook(stored({ 'panechorus.look': '{"theme":"nope"}' })).theme, 'honey');
  assert.equal(readLook(stored({ 'panechorus.look': 'not json' })).theme, 'honey');
});
