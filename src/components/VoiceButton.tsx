import { Loader2, Mic } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { send, sendSound } from '../api';
import { record, type Recording } from '../recorder';
import type { StudioState } from '../types';
import { hush, recognizer, type Recognition } from '../voice';
import { Button } from './ui';

const PROBLEMS: Record<string, string> = {
  'not-allowed': 'The microphone is blocked. Allow it for this window.',
  NotAllowedError: 'The microphone is blocked. Allow it for this window.',
  NotFoundError: 'No microphone was found.',
  'audio-capture': 'No microphone was found.',
  'no-speech': 'I did not hear anything.',
  network: 'The speech service could not be reached.',
};

/** Press, speak, and it stops by itself. The microphone is only on while the button glows. */
export function VoiceButton({ state, onText, onProblem }: { state: StudioState; onText: (text: string) => void; onProblem: (text: string) => void }) {
  const [now, setNow] = useState<'idle' | 'listening' | 'thinking'>('idle');
  const [level, setLevel] = useState(0);
  const recording = useRef<Recording | null>(null);
  const recognition = useRef<Recognition | null>(null);
  const by = state.settings.voiceHears;
  const Browser = recognizer();
  useEffect(() => () => {
    recording.current?.stop();
    recognition.current?.stop();
  }, []);

  const withBrowser = () => {
    if (!Browser) return onProblem('This browser cannot do that. Choose another way under Settings, Voice.');
    const next = new Browser();
    next.lang = navigator.language || 'en-US';
    next.onresult = (event) => {
      const spoken = event.results[0]?.[0]?.transcript?.trim();
      if (spoken) onText(spoken);
    };
    next.onerror = (event) => onProblem(PROBLEMS[event.error ?? ''] ?? '');
    next.onend = () => setNow('idle');
    recognition.current = next;
    setNow('listening');
    next.start();
  };

  const withApp = async () => {
    try {
      setNow('listening');
      if (by === 'app') void send('POST', '/voice/ready').catch(() => {}); // loads while you speak
      recording.current = await record(setLevel);
      const sound = await recording.current.sound;
      setLevel(0);
      if (!sound) return onProblem('I did not hear anything.');
      setNow('thinking');
      const { text, owner } = await sendSound(sound);
      if (owner === false) onProblem('That did not sound like you, so I ignored it.');
      else if (text) onText(text);
      else onProblem('I did not understand that. Try again, a little closer to the microphone.');
    } catch (cause) {
      onProblem(cause instanceof Error ? PROBLEMS[cause.name] ?? cause.message : 'That did not work.');
    } finally {
      setNow('idle');
    }
  };

  const press = () => {
    if (now === 'listening') return void (recording.current?.stop(), recognition.current?.stop());
    if (now === 'thinking') return;
    onProblem('');
    hush(); // or it would hear the agents
    if (by === 'browser') return withBrowser();
    if (by === 'app' && !state.voice.parts.some((part) => part !== 'owner'))
      return onProblem('Voice is an extra that you download once. Go to Settings, Voice.');
    void withApp();
  };
  return (
    <Button
      onClick={press}
      aria-label={now === 'listening' ? 'Stop listening' : 'Speak'}
      title="Say a task, such as “Mochi, open Calculator”, or “Pause everyone”."
      className={`!h-13 !w-13 !px-0 ${now === 'listening' ? '!text-rose-600 !border-rose-500' : ''}`}
      style={now === 'listening' ? { boxShadow: `0 0 0 ${3 + Math.min(12, level * 90)}px rgb(225 29 72 / .25)` } : undefined}
    >
      {now === 'thinking' ? <Loader2 className="h-4 w-4 animate-spin" /> : <Mic className="h-4 w-4" />}
    </Button>
  );
}
