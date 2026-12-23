import type { ScheduledTask } from './types';

/** What the user fills in. The service checks it and works out when it is due. */
export type Wish = Pick<ScheduledTask, 'task' | 'agentId' | 'repeat' | 'catchUp'> & { time: string; date: string; days: number[]; hours: number };

export const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
export const HOURS = [1, 2, 3, 4, 6, 8, 12];
const EVERY_DAY = [0, 1, 2, 3, 4, 5, 6];
const two = (n: number) => String(n).padStart(2, '0');
/** "2026-12-24", on the clock of this computer. */
export const dayOf = (date: Date) => `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;
const clock = (date: Date) => date.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
const later = (now: Date, days: number) => new Date(now.getFullYear(), now.getMonth(), now.getDate() + days);

export function newWish(now = new Date()): Wish {
  return { task: '', agentId: 'auto', repeat: 'days', time: '09:00', date: dayOf(later(now, 1)), days: EVERY_DAY, hours: 1, catchUp: true };
}

/** "Tomorrow, 9:00 AM" */
export function nextSays(iso: string, now = new Date()): string {
  const then = new Date(iso);
  const away = Math.round((new Date(then.getFullYear(), then.getMonth(), then.getDate()).getTime() - later(now, 0).getTime()) / 86_400_000);
  if (away === 0) return `Today, ${clock(then)}`;
  if (away === 1) return `Tomorrow, ${clock(then)}`;
  const day = away > 0 && away < 7
    ? then.toLocaleDateString([], { weekday: 'long' })
    : then.toLocaleDateString([], { month: 'short', day: 'numeric', ...(then.getFullYear() !== now.getFullYear() && { year: 'numeric' }) });
  return `${day}, ${clock(then)}`;
}

/** "Every weekday at 9:00 AM" */
export function whenSays(item: Pick<ScheduledTask, 'repeat' | 'time' | 'date' | 'days' | 'hours'>, now = new Date()): string {
  if (item.repeat === 'hours') return item.hours === 1 ? 'Every hour' : `Every ${item.hours} hours`;
  if (item.repeat === 'once') return `Once: ${nextSays(`${item.date}T${item.time}`, now)}`;
  const at = `at ${clock(new Date(`2026-01-01T${item.time}`))}`;
  const days = item.days ?? [];
  if (days.length === 7) return `Every day ${at}`;
  if (days.join() === '0,1,2,3,4') return `Every weekday ${at}`;
  if (days.join() === '5,6') return `Every weekend day ${at}`;
  const names = days.map((day) => DAYS[day]);
  return `Every ${names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names.at(-1)}` : names[0]} ${at}`;
}

const NUMBERS = ['', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve'];
const PARTS: Record<string, string> = { morning: '09:00', afternoon: '15:00', evening: '18:00', night: '21:00' };
const DAY = `(?:${DAYS.join('|')})`;
const PART = '(?:morning|afternoon|evening|night)';
const LIST = `${DAY}s?(?:(?:,? and |, ?)${DAY}s?)*`;
const COUNT = `(?:\\d{1,3}|${NUMBERS.slice(1).join('|')}|an?)`;
const AT = "(?:at|around) (?:noon|midnight|\\d{1,2}(?:[:.]\\d{2})?(?: ?(?:[ap]\\.?m\\b\\.?|o['’]?clock))?)(?: in the (?:morning|afternoon|evening)| at night)?";
const WHEN = [
  `(?:every|each) (?:${COUNT} )?hours?`, 'hourly',
  `(?:every|each) (?:day|weekday|week ?day|working day|weekend|${PART}|${LIST}(?: ${PART})?)`, 'daily', 'on (?:weekdays|weekends)',
  `(?:tomorrow|today|this)(?: ${PART})?`, 'tonight', `(?:on |next |on next )${DAY}(?: ${PART})?`, `in ${COUNT} (?:minutes?|hours?)`,
].join('|');
const PHRASE = `(?:${AT},? (?:${WHEN})|(?:${WHEN})(?:,? ${AT})?)`;
const FIRST = new RegExp(`^(?:please )?(${PHRASE})[,:]? (\\S.*)$`, 'is');
const LAST = new RegExp(`^(.*\\S?[^\\s,]),? (${PHRASE})[.!]?$`, 'is');

const count = (word: string) => (/^an?$/i.test(word) ? 1 : Number(word) || NUMBERS.indexOf(word.toLowerCase()));

function timeIn(phrase: string): string | null {
  const said = phrase.match(/(?:at|around) (noon|midnight|(\d{1,2})(?:[:.](\d{2}))?)/i);
  const part = phrase.match(/morning|afternoon|evening|night/i)?.[0].toLowerCase();
  if (!said) return part ? PARTS[part] : '09:00';
  if (/noon/i.test(said[1])) return '12:00';
  if (/midnight/i.test(said[1])) return '00:00';
  let hour = Number(said[2]);
  const exact = phrase.match(/\d ?([ap])\.?m\b/i)?.[1].toLowerCase();
  if (hour > 23 || Number(said[3] ?? 0) > 59 || (exact && (hour < 1 || hour > 12))) return null;
  if (exact) hour = (hour % 12) + (exact === 'p' ? 12 : 0);
  // "At 5" is hardly ever five in the morning, and "every evening at 8" never eight in the morning.
  else if (said[2].length === 1 && hour > 0 && part !== 'morning' && (part === 'night' ? hour > 4 : part ? true : hour < 7)) hour += 12;
  return `${two(hour)}:${said[3] ?? '00'}`;
}

/** Finds out whether a task says when to do it: "Every weekday at 9, tidy my downloads". It is only offered to the user, who sees and saves it. */
export function heardWhen(text: string, now = new Date()): Wish | null {
  const plain = text.trim().replace(/\s+/g, ' ');
  const first = plain.match(FIRST);
  const last = first ? null : plain.match(LAST);
  const phrase = (first?.[1] ?? last?.[2])?.toLowerCase();
  const rest = first?.[2] ?? last?.[1];
  // "A list for tomorrow" and "the news of today" say what it is about.
  if (!phrase || !rest || (last && /\b(?:for|from|of|about|until|till|by|since|than|before|after|and|is|are|on|the)$/i.test(rest))) return null;
  // Without a time these are often only words of the task: "Say what I did today".
  if (last && /^(?:today|tomorrow|this|on|next)\b/.test(phrase) && !/\bat\b|around|morning|afternoon|evening|night|weekdays|weekends/.test(phrase)) return null;
  const time = timeIn(phrase);
  if (!time) return null;
  const wish: Wish = { ...newWish(now), task: rest[0].toUpperCase() + rest.slice(1), time };

  if (/hourly|(?:every|each) .*hours?$/.test(phrase)) {
    const hours = count(phrase.match(/(?:every|each) (\S+) hours?/)?.[1] ?? 'a');
    return HOURS.includes(hours) ? { ...wish, repeat: 'hours', hours } : null;
  }
  const soon = phrase.match(/^in (\S+) (minute|hour)/);
  if (soon) {
    const then = new Date(now.getTime() + count(soon[1]) * (soon[2] === 'hour' ? 3_600_000 : 60_000));
    then.setSeconds(0);
    return then > now ? { ...wish, repeat: 'once', date: dayOf(then), time: `${two(then.getHours())}:${two(then.getMinutes())}` } : null;
  }
  const named = EVERY_DAY.filter((day) => phrase.includes(DAYS[day].toLowerCase()));
  if (/every|each|daily|on week/.test(phrase)) {
    return { ...wish, days: named.length ? named : /week ?day|working/.test(phrase) ? [0, 1, 2, 3, 4] : /weekend/.test(phrase) ? [5, 6] : EVERY_DAY };
  }
  const today = (now.getDay() + 6) % 7;
  const ahead = named.length ? (named[0] - today + 7) % 7 || 7 : phrase.includes('tomorrow') ? 1 : 0;
  const then = new Date(`${dayOf(later(now, ahead))}T${time}`);
  return then > now ? { ...wish, repeat: 'once', date: dayOf(then) } : null;
}
