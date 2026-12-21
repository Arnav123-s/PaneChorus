import { Moon, Sun } from 'lucide-react';
import type { EfficiencySettings, SafetyPolicy } from '../types';
import { estimateTokenSavingsPercent, getOverrideThresholdPx } from '../utils/agentLogic';

interface SafetyViewProps {
  policy: SafetyPolicy;
  onChangePolicy: (next: SafetyPolicy) => void;
  efficiency: EfficiencySettings;
  onChangeEfficiency: (next: EfficiencySettings) => void;
  darkMode: boolean;
  onToggleDarkMode: () => void;
}

const CONFIRM_TOGGLES: {
  key: keyof Pick<
    SafetyPolicy,
    | 'confirmFileDelete'
    | 'confirmAdminShell'
    | 'confirmExternalMessage'
    | 'confirmSystemConfig'
  >;
  title: string;
  description: string;
}[] = [
  {
    key: 'confirmFileDelete',
    title: 'Pause before deleting files',
    description: 'Require explicit approval before removing files, folders, or emptying Recycle Bin.',
  },
  {
    key: 'confirmAdminShell',
    title: 'Pause before elevated PowerShell commands',
    description: 'Hold cleanup scripts, firewall edits, or package uninstalls for review.',
  },
  {
    key: 'confirmExternalMessage',
    title: 'Pause before sending external messages',
    description: 'Confirm emails, chats, or file uploads before leaving your Windows PC.',
  },
  {
    key: 'confirmSystemConfig',
    title: 'Pause before changing Windows settings',
    description: 'Guard DNS, network adapters, startup items, and security preferences.',
  },
];

export function SafetyView({
  policy,
  onChangePolicy,
  efficiency,
  onChangeEfficiency,
  darkMode,
  onToggleDarkMode,
}: SafetyViewProps) {
  const savingsPct = estimateTokenSavingsPercent(
    efficiency.snapshotMode,
    efficiency.contextWindow,
  );

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
          Safety guardrails & token efficiency
        </h2>
        <p className="text-sm text-slate-600 dark:text-slate-300 mt-1">
          Control permissions across all virtual agent cursors, avoid repeated probing, and cut subscription token usage.
        </p>
      </div>

      {/* Confirmation rules */}
      <section className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 divide-y divide-slate-100 dark:divide-slate-800">
        {CONFIRM_TOGGLES.map((item) => {
          const checked = policy[item.key];
          return (
            <div key={item.key} className="p-4 flex items-center justify-between gap-4">
              <div>
                <p className="text-sm font-medium text-slate-900 dark:text-slate-100">
                  {item.title}
                </p>
                <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">
                  {item.description}
                </p>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={checked}
                aria-label={item.title}
                onClick={() => onChangePolicy({ ...policy, [item.key]: !checked })}
                className={`relative inline-flex h-6 w-11 shrink-0 rounded-full border-2 border-transparent transition-colors ${
                  checked ? 'bg-[#0067C0]' : 'bg-slate-300 dark:bg-slate-700'
                }`}
              >
                <span
                  aria-hidden="true"
                  className={`pointer-events-none inline-block h-5 w-5 rounded-full bg-white shadow transform transition-transform ${
                    checked ? 'translate-x-5' : 'translate-x-0'
                  }`}
                />
              </button>
            </div>
          );
        })}
      </section>

      {/* Token Efficiency & Probe Caching */}
      <section className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Speed, caching & token savings
            </h3>
            <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5 tabular-nums">
              Estimated reduction vs. sending full screenshots each step: ~{savingsPct}%
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
          <label className="block space-y-1.5">
            <span className="font-medium text-slate-700 dark:text-slate-300">
              Screen reading method
            </span>
            <select
              value={efficiency.snapshotMode}
              onChange={(e) =>
                onChangeEfficiency({
                  ...efficiency,
                  snapshotMode: e.target.value as EfficiencySettings['snapshotMode'],
                })
              }
              className="w-full h-9 rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 pl-3 pr-8 text-slate-900 dark:text-slate-100"
            >
              <option value="ui_delta">UI-tree delta (fastest & fewest tokens)</option>
              <option value="dxgi_game">DXGI Desktop Duplication (games & live UI)</option>
              <option value="active_window">Cropped active window</option>
              <option value="full_frame">Full screen frame</option>
            </select>
          </label>

          <label className="block space-y-1.5">
            <span className="font-medium text-slate-700 dark:text-slate-300">
              Input engine
            </span>
            <select
              value={efficiency.inputTransport}
              onChange={(e) =>
                onChangeEfficiency({
                  ...efficiency,
                  inputTransport: e.target.value as EfficiencySettings['inputTransport'],
                })
              }
              className="w-full h-9 rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 pl-3 pr-8 text-slate-900 dark:text-slate-100"
            >
              <option value="auto_adaptive">Auto-adaptive (UIA + DirectInput for games)</option>
              <option value="uia_postmessage">Non-hijacking UIA + PostMessage</option>
              <option value="sendinput_scancode">SendInput hardware scancodes (DirectX games)</option>
            </select>
          </label>

          <label className="block space-y-1.5">
            <span className="font-medium text-slate-700 dark:text-slate-300">
              Capture cadence (games / live screen)
            </span>
            <select
              value={efficiency.targetFps}
              onChange={(e) =>
                onChangeEfficiency({
                  ...efficiency,
                  targetFps: Number(e.target.value) as 15 | 60 | 120 | 240,
                })
              }
              className="w-full h-9 rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 pl-3 pr-8 text-slate-900 dark:text-slate-100 tabular-nums"
            >
              <option value={15}>15 FPS (low usage)</option>
              <option value={60}>60 FPS (smooth)</option>
              <option value={120}>120 FPS (fast action)</option>
              <option value={240}>240 FPS (competitive games)</option>
            </select>
          </label>

          <label className="block space-y-1.5">
            <span className="font-medium text-slate-700 dark:text-slate-300">
              Context history window
            </span>
            <select
              value={efficiency.contextWindow}
              onChange={(e) =>
                onChangeEfficiency({
                  ...efficiency,
                  contextWindow: e.target.value as EfficiencySettings['contextWindow'],
                })
              }
              className="w-full h-9 rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 pl-3 pr-8 text-slate-900 dark:text-slate-100"
            >
              <option value="compact">Compact (last 6 messages)</option>
              <option value="balanced">Balanced (last 12 messages)</option>
            </select>
          </label>
        </div>

        <div className="flex items-center justify-between gap-4 pt-4 border-t border-slate-100 dark:border-slate-800">
          <div className="min-w-0 flex-1">
            <p className="text-sm font-medium text-slate-900 dark:text-slate-100">
              Adaptive model self-tuning
            </p>
            <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">
              Let models cache improved UI anchors, switch between UI-tree and DXGI capture per app, and save hints locally in adaptive_hints.json.
            </p>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={efficiency.adaptiveOptimization}
            aria-label="Adaptive model self-tuning"
            onClick={() =>
              onChangeEfficiency({
                ...efficiency,
                adaptiveOptimization: !efficiency.adaptiveOptimization,
              })
            }
            className={`relative inline-flex h-6 w-11 shrink-0 rounded-full border-2 border-transparent transition-colors ${
              efficiency.adaptiveOptimization ? 'bg-[#0067C0]' : 'bg-slate-300 dark:bg-slate-700'
            }`}
          >
            <span
              aria-hidden="true"
              className={`pointer-events-none inline-block h-5 w-5 rounded-full bg-white shadow transform transition-transform ${
                efficiency.adaptiveOptimization ? 'translate-x-5' : 'translate-x-0'
              }`}
            />
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-4 border-t border-slate-100 dark:border-slate-800">
          <div>
            <p className="text-sm font-medium text-slate-900 dark:text-slate-100">
              Skip repeated agent probing
            </p>
            <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5 tabular-nums">
              Reuse verified connection status for {efficiency.cacheTtlMinutes} minutes unless an error occurs.
            </p>
          </div>
          <div className="flex items-center gap-3">
            <select
              aria-label="Probe cache duration"
              value={efficiency.cacheTtlMinutes}
              onChange={(e) =>
                onChangeEfficiency({
                  ...efficiency,
                  cacheTtlMinutes: Number(e.target.value) as 15 | 60 | 240,
                })
              }
              className="h-8 rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 pl-2 pr-7 text-xs text-slate-900 dark:text-slate-100"
            >
              <option value={15}>15m</option>
              <option value={60}>1h</option>
              <option value={240}>4h</option>
            </select>
            <button
              type="button"
              role="switch"
              aria-checked={efficiency.skipRepeatProbes}
              aria-label="Skip repeated agent probing"
              onClick={() =>
                onChangeEfficiency({
                  ...efficiency,
                  skipRepeatProbes: !efficiency.skipRepeatProbes,
                })
              }
              className={`relative inline-flex h-6 w-11 shrink-0 rounded-full border-2 border-transparent transition-colors ${
                efficiency.skipRepeatProbes ? 'bg-[#0067C0]' : 'bg-slate-300 dark:bg-slate-700'
              }`}
            >
              <span
                aria-hidden="true"
                className={`pointer-events-none inline-block h-5 w-5 rounded-full bg-white shadow transform transition-transform ${
                  efficiency.skipRepeatProbes ? 'translate-x-5' : 'translate-x-0'
                }`}
              />
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-4 border-t border-slate-100 dark:border-slate-800">
          <div>
            <p className="text-sm font-medium text-slate-900 dark:text-slate-100">
              Keep agent sessions warm
            </p>
            <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">
              Avoid cold-starting CLI/MCP bridges on every turn.
            </p>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={efficiency.keepSessionsWarm}
            aria-label="Keep agent sessions warm"
            onClick={() =>
              onChangeEfficiency({
                ...efficiency,
                keepSessionsWarm: !efficiency.keepSessionsWarm,
              })
            }
            className={`relative inline-flex h-6 w-11 shrink-0 rounded-full border-2 border-transparent transition-colors ${
              efficiency.keepSessionsWarm ? 'bg-[#0067C0]' : 'bg-slate-300 dark:bg-slate-700'
            }`}
          >
            <span
              aria-hidden="true"
              className={`pointer-events-none inline-block h-5 w-5 rounded-full bg-white shadow transform transition-transform ${
                efficiency.keepSessionsWarm ? 'translate-x-5' : 'translate-x-0'
              }`}
            />
          </button>
        </div>
      </section>

      {/* Override & Defaults */}
      <section className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-sm font-medium text-slate-900 dark:text-slate-100">
              Control mode pointer override sensitivity
            </p>
            <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5 tabular-nums">
              Applies only in single-cursor Control mode ({getOverrideThresholdPx(policy.overrideSensitivity)} px). Co-Work cursors never hijack your mouse.
            </p>
          </div>
          <div className="inline-flex items-center p-0.5 rounded-md bg-slate-200/70 dark:bg-slate-800">
            {(['high', 'medium', 'low'] as const).map((level) => (
              <button
                key={level}
                type="button"
                onClick={() => onChangePolicy({ ...policy, overrideSensitivity: level })}
                className={`px-3 py-1.5 rounded text-xs font-medium capitalize transition-colors ${
                  policy.overrideSensitivity === level
                    ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-sm'
                    : 'text-slate-600 dark:text-slate-300'
                }`}
              >
                {level}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-4 border-t border-slate-100 dark:border-slate-800">
          <div>
            <p className="text-sm font-medium text-slate-900 dark:text-slate-100">
              Default startup mode
            </p>
            <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">
              Start in multi-cursor Co-Work, Guide highlights, or single-cursor Control.
            </p>
          </div>
          <div className="inline-flex items-center p-0.5 rounded-md bg-slate-200/70 dark:bg-slate-800">
            {(
              [
                ['co_work', 'Co-Work'],
                ['guide', 'Guide'],
                ['control', 'Control'],
              ] as const
            ).map(([m, label]) => (
              <button
                key={m}
                type="button"
                onClick={() => onChangePolicy({ ...policy, defaultMode: m })}
                className={`px-3 py-1.5 rounded text-xs font-medium transition-colors ${
                  policy.defaultMode === m
                    ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-sm'
                    : 'text-slate-600 dark:text-slate-300'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-4 border-t border-slate-100 dark:border-slate-800">
          <div>
            <p className="text-sm font-medium text-slate-900 dark:text-slate-100">
              Workspace theme
            </p>
            <p className="text-xs text-slate-600 dark:text-slate-300 mt-0.5">
              Switch between light studio surfaces and dark mode.
            </p>
          </div>
          <button
            type="button"
            onClick={onToggleDarkMode}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-md border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-800 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            {darkMode ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
            {darkMode ? 'Light mode' : 'Dark mode'}
          </button>
        </div>
      </section>
    </div>
  );
}
