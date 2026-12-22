import { useEffect, useState } from 'react';

/** The colors of each look are in looks.css, under the same name. */
export const LOOKS = [
  ['honey', 'Honey meadow', 'Honey paper, cocoa and moss'],
  ['blossom', 'Cherry blossom', 'Soft pink, with falling petals'],
  ['lake', 'Quiet lake', 'Cool sand and teal water'],
  ['forest', 'Deep forest', 'Sage paper and dark firs'],
  ['autumn', 'Autumn leaves', 'Pumpkin, rust and falling leaves'],
  ['lavender', 'Lavender dusk', 'Lilac fields and violet hills'],
  ['snow', 'Snowy cabin', 'Winter blue, with falling snow'],
] as const;

export interface Look {
  theme: string;
  light: 'light' | 'dark' | 'auto';
  text: 'normal' | 'large' | 'larger';
  /** The time of day in the meadow. */
  time: 'clock' | 'day' | 'evening' | 'night';
  calm: boolean;
}

const FIRST: Look = { theme: 'honey', light: 'light', text: 'normal', time: 'clock', calm: false };
const KEY = 'panechorus.look';

export function readLook(storage: Pick<Storage, 'getItem'>): Look {
  let saved: Partial<Look> = {};
  try {
    saved = JSON.parse(storage.getItem(KEY) ?? '{}') ?? {};
  } catch { /* start with the first look */ }
  // From before there were looks.
  const before: Partial<Look> = { light: storage.getItem('panechorus.dark') === 'true' ? 'dark' : 'light', calm: storage.getItem('panechorus.calm') === 'true' };
  const look = { ...FIRST, ...before, ...saved };
  return LOOKS.some(([id]) => id === look.theme) ? look : { ...look, theme: FIRST.theme };
}

/** How the app looks in this window. Kept in the browser, because it is about this screen and not about the agents. */
export function useLook() {
  const [look, setLook] = useState(() => readLook(localStorage));
  const [darkOutside, setDarkOutside] = useState(() => matchMedia('(prefers-color-scheme: dark)').matches);
  const dark = look.light === 'dark' || (look.light === 'auto' && darkOutside);

  useEffect(() => {
    const media = matchMedia('(prefers-color-scheme: dark)');
    const change = () => setDarkOutside(media.matches);
    media.addEventListener('change', change);
    return () => media.removeEventListener('change', change);
  }, []);
  useEffect(() => {
    const page = document.documentElement;
    page.dataset.look = look.theme;
    page.classList.toggle('dark', dark);
    page.classList.toggle('calm', look.calm);
    page.style.fontSize = { normal: '', large: '112.5%', larger: '125%' }[look.text] ?? '';
    localStorage.setItem(KEY, JSON.stringify(look));
  }, [look, dark]);

  return { look, dark, change: (part: Partial<Look>) => setLook((now) => ({ ...now, ...part })) };
}
