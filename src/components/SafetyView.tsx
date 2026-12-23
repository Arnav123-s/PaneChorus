import { Check } from 'lucide-react';
import { useRef, useState } from 'react';
import { send, type Run } from '../api';
import { MODE_LABELS, RANK_LABELS } from '../labels';
import type { DesktopMode, SafetyPolicy, SettingsPatch, StudioSettings, StudioState } from '../types';
import type { Look } from '../looks';
import { LookPicker } from './LookPicker';
import { VoiceCard } from './VoiceCard';
import { still } from './Buddy';
import { Card, Field, INPUT, Toggle } from './ui';

const CONFIRM: [keyof SafetyPolicy, string, string][] = [
  ['confirmFileDelete', 'Deleting or replacing', 'Delete, discard, overwrite, or replace text the agent did not write.'],
  ['confirmAdminShell', 'Running commands', 'Any command outside a short read-only list, and typing into a terminal.'],
  ['confirmExternalMessage', 'Sending something out', 'Send, submit, share, pay, sign in, or open a site you did not name.'],
  ['confirmSystemConfig', 'Changing the system', 'Install, uninstall, or change a system setting.'],
];

const KINDS = {
  confirmFileDelete: 'file_delete', confirmAdminShell: 'admin_shell', confirmExternalMessage: 'external_message', confirmSystemConfig: 'system_config',
} as const;
const PLACES = [['looks', 'How it looks'], ['voice', 'Voice'], ['ask', 'Ask me before'], ['powers', 'Who may say yes'], ['working', 'Working'], ['usage', 'Usage']];
const BOSSES = ['submanager', 'manager', 'head'] as const;

export function SafetyView({ state, run, look, dark, change }: {
  state: StudioState; run: Run; look: Look; dark: boolean; change: (part: Partial<Look>) => void;
}) {
  const { policy, settings } = state;
  const [saved, setSaved] = useState(0);
  const timer = useRef(0);
  const save = async (patch: SettingsPatch) => {
    if (!(await run(send('PUT', '/settings', patch)))) return;
    setSaved((n) => n + 1);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setSaved(0), 1600);
  };

  return (
    <div className="flex flex-col gap-5 xl:flex-row-reverse xl:justify-end xl:gap-8">
      <nav aria-label="Settings" className="flex shrink-0 flex-wrap gap-1 self-start xl:sticky xl:top-22 xl:w-48 xl:flex-col">
        {PLACES.map(([id, name]) => (
          <button
            key={id} type="button" onClick={() => document.getElementById(`set-${id}`)?.scrollIntoView({ behavior: still() ? 'auto' : 'smooth' })}
            className="rounded-xl px-3 py-2 text-left text-sm font-medium text-slate-600 dark:text-slate-300 transition-colors hover:bg-white dark:hover:bg-slate-900 hover:text-slate-900 dark:hover:text-white focus-visible:outline-2 focus-visible:outline-brand"
          >
            {name}
          </button>
        ))}
      </nav>
      <p role="status" className="pointer-events-none fixed inset-x-0 bottom-6 z-40 !m-0 flex justify-center">
        {saved > 0 && <span key={saved} className="pop-in inline-flex items-center gap-1.5 rounded-full bg-slate-900 dark:bg-slate-100 px-4 py-2 text-sm font-semibold text-white dark:text-slate-900 shadow-lg"><Check className="h-4 w-4" /> Saved</span>}
      </p>
      <div className="min-w-0 max-w-3xl flex-1 space-y-5">
      <div id="set-looks" className="scroll-mt-20"><LookPicker look={look} dark={dark} change={change} /></div>
      <div id="set-voice" className="scroll-mt-20"><VoiceCard state={state} run={run} save={(patch) => void save(patch)} /></div>
      <Card id="set-ask" title="Ask me before" hint="Checked by PaneChorus itself, from what is really on screen. A model cannot switch this off or talk its way past it.">
        <div className="divide-y divide-slate-100 dark:divide-slate-800">
          {CONFIRM.map(([key, title, hint]) => (
            <Row key={key} title={title} hint={hint}>
              <Toggle label={title} checked={policy[key] as boolean} onChange={(on) => void save({ policy: { [key]: on } })} />
            </Row>
          ))}
        </div>
        <p className="mt-3 text-sm text-slate-500 dark:text-slate-400">
          An agent with “Always ask before risky steps” still asks, even if a rule here is off.
        </p>
      </Card>

      <Card
        id="set-powers"
        title="Who may say yes for you"
        hint="A higher-ranked agent can answer lower-ranked ones, so you are asked less. You give out ranks under My agents."
      >
        <div className="overflow-x-auto">
          <table className="w-full min-w-120 text-sm">
            <thead>
              <tr>
                <td />
                {BOSSES.map((rank) => <th key={rank} scope="col" className="px-2 pb-2 font-semibold">{RANK_LABELS[rank]}</th>)}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {CONFIRM.map(([key, title]) => (
                <tr key={key}>
                  <th scope="row" className="py-3 text-left font-medium">{title}</th>
                  {BOSSES.map((rank) => {
                    const kind = KINDS[key as keyof typeof KINDS];
                    const has = settings.rankPowers[rank];
                    return (
                      <td key={rank} className="py-3 text-center">
                        <Toggle
                          label={`${RANK_LABELS[rank]} may allow: ${title}`}
                          checked={has.includes(kind)}
                          onChange={(on) => void save({ settings: { rankPowers: { ...settings.rankPowers, [rank]: on ? [...has, kind] : has.filter((k) => k !== kind) } } })}
                        />
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-sm text-slate-500 dark:text-slate-400">
          Agents can be wrong or be tricked by text on the screen, so only hand over what you can undo. Payments, passwords, signing in and
          your real mouse always come to you. Every answer is in the chat “Everyone”.
        </p>
      </Card>

      <Card id="set-working" title="Working">
        <div className="grid sm:grid-cols-2 gap-4">
          <Field label="How agents work, unless you choose something else">
            <select value={policy.defaultMode} onChange={(e) => void save({ policy: { defaultMode: e.target.value as DesktopMode } })} className={INPUT}>
              {Object.entries(MODE_LABELS).map(([id, label]) => (
                <option key={id} value={id}>{label}</option>
              ))}
            </select>
          </Field>
          <Field label="When an agent uses your mouse and you move it">
            <select
              value={policy.overrideSensitivity}
              onChange={(e) => void save({ policy: { overrideSensitivity: e.target.value as SafetyPolicy['overrideSensitivity'] } })}
              className={INPUT}
            >
              <option value="high">Pause at a slight movement</option>
              <option value="medium">Pause at a normal movement</option>
              <option value="low">Pause only at a large movement</option>
            </select>
          </Field>
          <Field label="How agents ask for permission" hint="None of these takes your keyboard. Rest the mouse on the pet or pointer to open its card.">
            <select value={settings.askStyle} onChange={(e) => void save({ settings: { askStyle: e.target.value as StudioSettings['askStyle'] } })} className={INPUT}>
              <option value="card">A small card in the corner of the screen</option>
              <option value="pet">The agent's pet, following your mouse</option>
              <option value="pointer">A simple pointer that follows your mouse</option>
              <option value="hidden">Hidden: requests wait in this window</option>
            </select>
          </Field>
          <Field label="Messages while you do something else" hint="From your computer, as from any other app. You never have to give a permission there.">
            <select value={settings.notify} onChange={(e) => void save({ settings: { notify: e.target.value as StudioSettings['notify'] } })} className={INPUT}>
              <option value="all">When an agent is done or needs your OK</option>
              <option value="questions">Only when an agent needs your OK</option>
              <option value="off">None</option>
            </select>
          </Field>
          <Field label="Most agents working at once" hint="Protects this computer. New agents also wait when memory is nearly full.">
            <select value={settings.maxAgentsAtOnce} onChange={(e) => void save({ settings: { maxAgentsAtOnce: Number(e.target.value) } })} className={INPUT}>
              {[1, 2, 3, 4, 6, 8].map((n) => <option key={n}>{n}</option>)}
            </select>
          </Field>
        </div>
        <div className="mt-2 divide-y divide-slate-100 dark:divide-slate-800">
          <Row title="Show the agents' pointers" hint="Each with its name, on top of your screen. Agents work on either way, and “Show me how” always points.">
            <Toggle label="Show the agents' pointers" checked={settings.showPointers} onChange={(on) => void save({ settings: { showPointers: on } })} />
          </Row>
          <Row title="Work by hand" hint="You see each pointer look for an app, press it and write bit by bit. It uses no tokens. Off is a second or two faster.">
            <Toggle label="Work by hand" checked={settings.byHand} onChange={(on) => void save({ settings: { byHand: on } })} />
          </Row>
          <Row title="Show the model on the pointers" hint="Behind the name, so you see which model works where.">
            <Toggle label="Show the model on the pointers" checked={settings.showModels} onChange={(on) => void save({ settings: { showModels: on } })} />
          </Row>
          <Row title="Start tasks straight after dictation" hint="Off: you can read the text first.">
            <Toggle label="Start tasks straight after dictation" checked={policy.voiceAutoSend} onChange={(on) => void save({ policy: { voiceAutoSend: on } })} />
          </Row>
        </div>
      </Card>

      <Card id="set-usage" title="Usage" hint="Token counts in the app are the ones your providers report.">
        <div className="grid sm:grid-cols-2 gap-4">
          <Field label="What agents see" hint="Pictures go only to models marked as understanding them.">
            <select value={settings.snapshotMode} onChange={(e) => void save({ settings: { snapshotMode: e.target.value as typeof settings.snapshotMode } })} className={INPUT}>
              <option value="ui_tree">Text of the window (fewest tokens)</option>
              <option value="active_window">Text and a picture of the window</option>
              <option value="full_frame">Text and a picture of the whole screen</option>
            </select>
          </Field>
          <Field label="How much agents remember">
            <select value={settings.contextWindow} onChange={(e) => void save({ settings: { contextWindow: e.target.value as typeof settings.contextWindow } })} className={INPUT}>
              <option value="compact">Last 8 steps, 6 chat messages</option>
              <option value="balanced">Last 16 steps, 12 chat messages</option>
            </select>
          </Field>
          <Field label="Most steps per task">
            <select value={settings.maxStepsPerTask} onChange={(e) => void save({ settings: { maxStepsPerTask: Number(e.target.value) } })} className={INPUT}>
              {[10, 20, 40, 60].map((n) => <option key={n}>{n}</option>)}
            </select>
          </Field>
          <Field label="Token limit per task">
            <select value={settings.maxTokensPerTask} onChange={(e) => void save({ settings: { maxTokensPerTask: Number(e.target.value) } })} className={INPUT}>
              {[50_000, 200_000, 1_000_000].map((n) => <option key={n} value={n}>{n.toLocaleString()}</option>)}
            </select>
          </Field>
        </div>
      </Card>
      </div>
    </div>
  );
}

function Row({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="py-3 flex items-center justify-between gap-4">
      <div className="text-sm">
        <p className="text-sm font-medium">{title}</p>
        {hint && <p className="mt-0.5 text-slate-500 dark:text-slate-400">{hint}</p>}
      </div>
      {children}
    </div>
  );
}
