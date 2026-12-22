import { send, type Run } from '../api';
import { MODE_LABELS } from '../labels';
import type { DesktopMode, SafetyPolicy, SettingsPatch, StudioState } from '../types';
import { Card, Field, INPUT, Toggle } from './ui';

const CONFIRM: [keyof SafetyPolicy, string, string][] = [
  ['confirmFileDelete', 'Deleting or replacing', 'Delete, discard, overwrite, or replace text the agent did not write.'],
  ['confirmAdminShell', 'Running commands', 'Any command outside a short read-only list, and typing into a terminal.'],
  ['confirmExternalMessage', 'Sending something out', 'Send, submit, share, pay, sign in, or open a site you did not name.'],
  ['confirmSystemConfig', 'Changing the system', 'Install, uninstall, or change a system setting.'],
];

export function SafetyView({ state, run, dark, onDark }: { state: StudioState; run: Run; dark: boolean; onDark: (on: boolean) => void }) {
  const { policy, settings } = state;
  const save = (patch: SettingsPatch) => void run(send('PUT', '/settings', patch));

  return (
    <div className="space-y-5 max-w-3xl">
      <Card title="Ask me before" hint="Checked by PaneChorus itself, from what is really on screen. A model cannot switch this off or talk its way past it.">
        <div className="divide-y divide-slate-100 dark:divide-slate-800">
          {CONFIRM.map(([key, title, hint]) => (
            <Row key={key} title={title} hint={hint}>
              <Toggle label={title} checked={policy[key] as boolean} onChange={(on) => save({ policy: { [key]: on } })} />
            </Row>
          ))}
        </div>
        <p className="mt-3 text-xs text-slate-500 dark:text-slate-400">
          An agent with “Always ask before risky steps” still asks, even if a rule here is off.
        </p>
      </Card>

      <Card title="Working">
        <div className="grid sm:grid-cols-2 gap-4">
          <Field label="Mode when the app opens">
            <select value={policy.defaultMode} onChange={(e) => save({ policy: { defaultMode: e.target.value as DesktopMode } })} className={INPUT}>
              {Object.entries(MODE_LABELS).map(([id, label]) => (
                <option key={id} value={id}>{label}</option>
              ))}
            </select>
          </Field>
          <Field label="Mouse takeover in Control mode">
            <select
              value={policy.overrideSensitivity}
              onChange={(e) => save({ policy: { overrideSensitivity: e.target.value as SafetyPolicy['overrideSensitivity'] } })}
              className={INPUT}
            >
              <option value="high">Pause at a slight movement</option>
              <option value="medium">Pause at a normal movement</option>
              <option value="low">Pause only at a large movement</option>
            </select>
          </Field>
          <Field label="Most agents working at once" hint="Protects this computer. New agents also wait when memory is nearly full.">
            <select value={settings.maxAgentsAtOnce} onChange={(e) => save({ settings: { maxAgentsAtOnce: Number(e.target.value) } })} className={INPUT}>
              {[1, 2, 3, 4, 6, 8].map((n) => <option key={n}>{n}</option>)}
            </select>
          </Field>
        </div>
        <div className="mt-2 divide-y divide-slate-100 dark:divide-slate-800">
          <Row title="Show the agents' pointers" hint="Each with its name, on top of your screen. Agents work on either way, and Guide mode always points.">
            <Toggle label="Show the agents' pointers" checked={settings.showPointers} onChange={(on) => save({ settings: { showPointers: on } })} />
          </Row>
          <Row title="Ask for permission in a corner of the screen" hint="A small card that does not take your keyboard. Off: requests wait in this window.">
            <Toggle label="Ask for permission in a corner of the screen" checked={settings.askOnScreen} onChange={(on) => save({ settings: { askOnScreen: on } })} />
          </Row>
          <Row title="Start tasks straight after dictation" hint="Off: you can read the text first.">
            <Toggle label="Start tasks straight after dictation" checked={policy.voiceAutoSend} onChange={(on) => save({ policy: { voiceAutoSend: on } })} />
          </Row>
          <Row title="Dark mode">
            <Toggle label="Dark mode" checked={dark} onChange={onDark} />
          </Row>
        </div>
      </Card>

      <Card title="Usage" hint="Token counts in the app are the ones your providers report.">
        <div className="grid sm:grid-cols-2 gap-4">
          <Field label="What agents see" hint="Pictures go only to models marked as understanding them.">
            <select value={settings.snapshotMode} onChange={(e) => save({ settings: { snapshotMode: e.target.value as typeof settings.snapshotMode } })} className={INPUT}>
              <option value="ui_tree">Text of the window (fewest tokens)</option>
              <option value="active_window">Text and a picture of the window</option>
              <option value="full_frame">Text and a picture of the whole screen</option>
            </select>
          </Field>
          <Field label="How much agents remember">
            <select value={settings.contextWindow} onChange={(e) => save({ settings: { contextWindow: e.target.value as typeof settings.contextWindow } })} className={INPUT}>
              <option value="compact">Last 8 steps, 6 chat messages</option>
              <option value="balanced">Last 16 steps, 12 chat messages</option>
            </select>
          </Field>
          <Field label="Most steps per task">
            <select value={settings.maxStepsPerTask} onChange={(e) => save({ settings: { maxStepsPerTask: Number(e.target.value) } })} className={INPUT}>
              {[10, 20, 40, 60].map((n) => <option key={n}>{n}</option>)}
            </select>
          </Field>
          <Field label="Token limit per task">
            <select value={settings.maxTokensPerTask} onChange={(e) => save({ settings: { maxTokensPerTask: Number(e.target.value) } })} className={INPUT}>
              {[50_000, 200_000, 1_000_000].map((n) => <option key={n} value={n}>{n.toLocaleString()}</option>)}
            </select>
          </Field>
        </div>
      </Card>
    </div>
  );
}

function Row({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="py-3 flex items-center justify-between gap-4">
      <div className="text-xs">
        <p className="text-sm font-medium">{title}</p>
        {hint && <p className="mt-0.5 text-slate-500 dark:text-slate-400">{hint}</p>}
      </div>
      {children}
    </div>
  );
}
