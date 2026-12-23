import { Volume2 } from 'lucide-react';
import { useState } from 'react';
import { send, type Run } from '../api';
import { base64, record } from '../recorder';
import type { SettingsPatch, StudioState, VoicePart } from '../types';
import { recognizer, say, useVoice, type Voice } from '../voice';
import { Button, Card, Field, INPUT, Segmented, Toggle } from './ui';

const SENTENCES = [
  'The quick brown fox runs over the hill while the little penguin watches from the lake.',
  'Please open the calculator and work out how much we need for twelve guests.',
  'On a quiet evening I like to sit by the window and write a few lines about my day.',
];

export function VoiceCard({ state, run, save }: { state: StudioState; run: Run; save: (patch: SettingsPatch) => void }) {
  const { voice, change } = useVoice();
  const { settings, voice: parts } = state;
  const has = (part: VoicePart) => parts.parts.includes(part);
  const speaker = state.agents.find((a) => a.lastStatus === 'ready') ?? state.agents[0];
  const named = (id: string) => state.agents.find((a) => a.id === id)?.name ?? id;
  const downloaded = parts.parts.length > 0;

  const part = (id: VoicePart, title: string, says: string) => {
    const coming = parts.progress?.part === id ? parts.progress : null;
    return (
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0 flex-1 basis-60">
          <p className="text-sm font-medium">{title}</p>
          <p className="text-sm text-slate-500 dark:text-slate-400">{says}</p>
          {coming?.error && <p role="alert" className="text-sm text-rose-700 dark:text-rose-300">{coming.error}</p>}
        </div>
        {has(id) ? <Button onClick={() => run(send('POST', '/voice/remove', { part: id }))}>Remove</Button>
          : (
            <Button disabled={Boolean(parts.progress && !parts.progress.error)} onClick={() => run(send('POST', '/voice/install', { part: id }))}>
              {coming && !coming.error ? `${coming.percent}%` : `Download, ${parts.sizes[id]} MB`}
            </Button>
          )}
      </div>
    );
  };

  return (
    <Card title="Voice" hint="Talk to your agents, and let them answer out loud. An extra: PaneChorus works fully without it.">
      <div className="space-y-4">
        <div className="flex items-start justify-between gap-4">
          <div>
            <p className="text-sm font-medium">Use voice</p>
            <p className="text-sm text-slate-500 dark:text-slate-400">
              {settings.voice ? 'The microphone is only on after you press its button, and goes off when you stop talking.' : 'Off. No button, nothing listens, nobody talks. It stays off until you switch it on here.'}
            </p>
          </div>
          <Toggle label="Use voice" checked={settings.voice} onChange={(on) => save({ settings: { voice: on } })} />
        </div>

        {settings.voice && (
          <>
            <Field label="Who understands me">
              <select value={settings.voiceHears} onChange={(e) => save({ settings: { voiceHears: e.target.value } })} className={INPUT}>
                <option value="app" disabled={!parts.possible}>This computer. Your voice stays here</option>
                {(recognizer() || settings.voiceHears === 'browser') && <option value="browser">My browser. Usually sends your voice to its online service</option>}
                {parts.services.filter((s) => s.hears).map((s) => <option key={s.id} value={s.id}>{named(s.id)}’s service. Sends your voice there, and uses your API key</option>)}
              </select>
            </Field>
            {settings.voiceHears === 'app' && (
              <div className="space-y-3 rounded-xl border border-slate-200 p-3.5 dark:border-slate-700">
                {part('english', 'English', 'Small and very fast. A good start for every computer.')}
                {part('languages', '25 European languages', 'Large, and a little slower. Uses about 1 GB of memory for up to 5 minutes after you speak.')}
              </div>
            )}

            {settings.voiceHears !== 'browser' && (
              <div className="space-y-3 border-t border-slate-100 pt-4 dark:border-slate-800">
                {part('owner', 'Know my voice', 'Agents ignore other people nearby. It tells people apart, but a good recording of you can fool it, so it never allows anything risky.')}
                {has('owner') && <Learn known={parts.knowsOwner} run={run} />}
                {has('owner') && parts.knowsOwner && (
                  <div className="flex items-center justify-between gap-4">
                    <p className="text-sm font-medium">Only listen to me</p>
                    <Toggle label="Only listen to me" checked={settings.voiceOnlyMe} onChange={(on) => save({ settings: { voiceOnlyMe: on } })} />
                  </div>
                )}
              </div>
            )}

            <div className="flex flex-wrap items-end gap-4 border-t border-slate-100 pt-4 dark:border-slate-800">
              <div className="min-w-0 max-w-full">
                <p className="mb-1.5 text-sm font-medium">Agents talk</p>
                <Segmented
                  label="Agents talk" value={voice.talk} onChange={(talk: Voice['talk']) => change({ talk })}
                  options={[['off', 'Never'], ['questions', 'When they need me'], ['all', 'Also when they are done']]}
                />
              </div>
              <Field label="With the voice of">
                <select value={settings.voiceSpeaks} onChange={(e) => save({ settings: { voiceSpeaks: e.target.value } })} className={INPUT}>
                  <option value="computer">This computer</option>
                  {parts.services.filter((s) => s.speaks).map((s) => <option key={s.id} value={s.id}>{named(s.id)}’s service, with your API key</option>)}
                </select>
              </Field>
              <Field label="Speed">
                <select value={voice.speed} onChange={(e) => change({ speed: Number(e.target.value) })} className={INPUT}>
                  <option value={0.8}>Slow</option>
                  <option value={1}>Normal</option>
                  <option value={1.3}>Fast</option>
                </select>
              </Field>
              {speaker && <Button onClick={() => say(speaker.id, `Hi, I am ${speaker.name}. This is how I sound.`, voice.speed, settings.voiceSpeaks)}><Volume2 className="h-4 w-4" /> Listen</Button>}
            </div>
            <p className="text-sm text-slate-500 dark:text-slate-400">
              Say “Mochi, open Calculator” with the name of an agent, “Pause everyone”, “Continue” or “Stop everyone”. Plans such as ChatGPT Plus or Claude
              Max do not let other apps use their voice; API keys do.
            </p>
          </>
        )}
        {downloaded && (
          <Button onClick={() => run(send('POST', '/voice/remove'))}>Remove everything about voice from this computer</Button>
        )}
      </div>
    </Card>
  );
}

/** Reads three sentences. Only a list of numbers about the voice is kept, on this computer. */
function Learn({ known, run }: { known: boolean; run: Run }) {
  const [at, setAt] = useState(-1);
  const learn = async () => {
    const sounds: string[] = [];
    try {
      for (let i = 0; i < SENTENCES.length; i++) {
        setAt(i);
        const sound = await (await record()).sound;
        if (!sound) throw new Error('I did not hear anything. Try again.');
        sounds.push(base64(sound));
      }
      await run(send('POST', '/voice/owner', { sounds }));
    } catch (cause) {
      await run(Promise.reject(cause));
    } finally {
      setAt(-1);
    }
  };
  if (at >= 0) {
    return (
      <div role="status" className="rounded-xl bg-brand/10 p-4">
        <p className="text-sm">Read this aloud, {at + 1} of {SENTENCES.length}:</p>
        <p className="mt-1 text-lg font-semibold">{SENTENCES[at]}</p>
      </div>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-3">
      <Button onClick={() => void learn()}>{known ? 'Learn my voice again' : 'Learn my voice'}</Button>
      <p className="flex-1 basis-60 text-sm text-slate-500 dark:text-slate-400">
        You read three sentences. PaneChorus keeps a list of numbers that describes your voice, on this computer only, and no recording.
      </p>
    </div>
  );
}
