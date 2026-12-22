import { useEffect, useRef, useState } from 'react';
import { isActive, plainSummary } from './labels.ts';
import type { AgentProfile, AgentTask, Approval, StudioSettings } from './types.ts';

/** What agents say out loud. Kept in the browser, like the look. */
export interface Voice {
  talk: 'off' | 'questions' | 'all';
  speed: number;
}

const KEY = 'panechorus.voice';
const FIRST: Voice = { talk: 'off', speed: 1 };

export function readVoice(storage: Pick<Storage, 'getItem'>): Voice {
  try {
    return { ...FIRST, ...JSON.parse(storage.getItem(KEY) ?? '{}') };
  } catch {
    return FIRST;
  }
}

/** Kept by everybody who uses it at the same time. */
const listeners = new Set<(voice: Voice) => void>();

export function useVoice() {
  const [voice, setVoice] = useState(() => readVoice(localStorage));
  useEffect(() => {
    listeners.add(setVoice);
    return () => void listeners.delete(setVoice);
  }, []);
  const change = (part: Partial<Voice>) => {
    const next = { ...readVoice(localStorage), ...part };
    localStorage.setItem(KEY, JSON.stringify(next));
    if (next.talk === 'off') hush();
    listeners.forEach((tell) => tell(next));
  };
  return { voice, change };
}

/** The same agent always sounds the same, and different ones differ in pitch even where the computer has a single voice. */
export function soundOf(id: string, voices: number): { voice: number; pitch: number } {
  let number = 7;
  for (const letter of id) number = (number * 31 + letter.charCodeAt(0)) >>> 0;
  return { voice: voices ? number % voices : -1, pitch: 0.75 + ((number >>> 4) % 8) * 0.1 };
}

let queue = Promise.resolve();
let playing: HTMLAudioElement | null = null;

export function hush() {
  window.speechSynthesis?.cancel();
  playing?.pause();
  playing = null;
  queue = Promise.resolve();
}

/** `by`: 'computer', or the service that the user chose. If that fails, the computer says it. */
export function say(agentId: string, text: string, speed: number, by = 'computer') {
  if (by === 'computer') return sayHere(agentId, text, speed);
  queue = queue.then(async () => {
    try {
      const url = URL.createObjectURL(await (await import('./api.ts')).fetchSpeech(agentId, text));
      const audio = new Audio(url);
      playing = audio;
      audio.playbackRate = speed;
      await new Promise<void>((done, failed) => {
        audio.onended = audio.onpause = () => done();
        audio.onerror = () => failed(new Error());
        audio.play().catch(failed);
      });
      URL.revokeObjectURL(url);
    } catch {
      sayHere(agentId, text, speed);
    }
  });
}

function sayHere(agentId: string, text: string, speed: number) {
  const speech = window.speechSynthesis;
  if (!speech) return;
  const lang = document.documentElement.lang || 'en';
  // Voices of the computer itself: nothing is sent anywhere.
  const voices = speech.getVoices().filter((v) => v.localService && v.lang.toLowerCase().startsWith(lang));
  const sound = soundOf(agentId, voices.length);
  const line = new SpeechSynthesisUtterance(text.slice(0, 240));
  if (voices[sound.voice]) line.voice = voices[sound.voice];
  Object.assign(line, { lang, pitch: sound.pitch, rate: speed });
  speech.speak(line);
}

/** What there is to say about changes. Never the exact content, which others in the room could hear. */
export function news(before: { asked: Set<string>; working: Set<string> }, approvals: Approval[], tasks: AgentTask[], talk: Voice['talk']): [string, string][] {
  if (talk === 'off') return [];
  const lines: [string, string][] = approvals.filter((a) => !before.asked.has(a.id)).map((a) => [a.agentId, `${a.agentName} has a question for you.`]);
  if (talk === 'all') {
    for (const task of tasks) {
      if (!isActive(task) && before.working.has(task.id) && task.status !== 'stopped') lines.push([task.agentId, `${task.agentName}: ${plainSummary(task) || 'All done.'}`]);
    }
  }
  return lines;
}

export function useSpokenNews(approvals: Approval[], tasks: AgentTask[], settings: Pick<StudioSettings, 'voice' | 'voiceSpeaks'> | undefined) {
  const on = settings?.voice, by = settings?.voiceSpeaks;
  const { voice } = useVoice();
  const before = useRef<{ asked: Set<string>; working: Set<string> } | null>(null);
  useEffect(() => {
    if (on === undefined) return void (before.current = null); // what was already there is no news
    if (before.current) news(before.current, approvals, tasks, on ? voice.talk : 'off').forEach(([id, text]) => say(id, text, voice.speed, by));
    before.current = { asked: new Set(approvals.map((a) => a.id)), working: new Set(tasks.filter(isActive).map((t) => t.id)) };
  }, [approvals, tasks, voice, on, by]);
  useEffect(() => {
    if (on === false) hush();
  }, [on]);
}

const ORDERS = new Set('open write tell run move find make show close work read play type check look copy save send start press click give help what when where which'.split(' '));

/** Speech models spell names their own way, such as "Moshi" for Mochi. */
function sounds(said: string, name: string, greeted: boolean): boolean {
  const [a, b] = [said, name].map((text) => text.toLowerCase().replace(/[^\p{L}\p{N}]/gu, ''));
  if (a === b) return true;
  if (b.length < 4 || ORDERS.has(a)) return false;
  let row = [...Array(b.length + 1).keys()];
  for (let i = 1; i <= a.length; i++) {
    const next = [i];
    for (let j = 1; j <= b.length; j++) next[j] = Math.min(row[j] + 1, next[j - 1] + 1, row[j - 1] + Number(a[i - 1] !== b[j - 1]));
    row = next;
  }
  return row[b.length] <= (b.length > 6 || greeted ? 2 : 1);
}

export type Spoken = { kind: 'pause' | 'resume' | 'stop' } | { kind: 'task'; agentId?: string; text: string };

/** "Pause everyone", or a task, which can begin with the name of an agent. A permission can never be given by voice: anybody nearby could. */
export function understand(spoken: string, agents: Pick<AgentProfile, 'id' | 'name'>[]): Spoken {
  const plain = spoken.trim().replace(/[.!]+$/, '');
  const order = plain.toLowerCase().match(/^(?:please )?(pause|stop|resume|continue)(?: (?:everyone|everybody|all|all agents|all of them))?$/)?.[1];
  if (order) return { kind: order === 'continue' ? 'resume' : (order as 'pause' | 'stop' | 'resume') };
  const [, greeting, rest] = plain.match(/^((?:hey|hi|ok|okay),? )?(.*)$/is)!;
  for (const agent of [...agents].sort((a, b) => b.name.length - a.name.length)) {
    const words = agent.name.split(/\s+/).length;
    const said = rest.match(new RegExp(`^((?:\\S+\\s+){${words - 1}}\\S+?)[,:.!]?\\s+(\\S.*)$`, 's'));
    if (said && sounds(said[1], agent.name, Boolean(greeting))) return { kind: 'task', agentId: agent.id, text: said[2][0].toUpperCase() + said[2].slice(1) };
  }
  return { kind: 'task', text: spoken.trim() };
}

export interface Recognition {
  lang: string;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((event: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}
type Recognizer = new () => Recognition;

export function recognizer(): Recognizer | undefined {
  const win = window as unknown as Record<string, Recognizer | undefined>;
  return win.SpeechRecognition ?? win.webkitSpeechRecognition;
}
