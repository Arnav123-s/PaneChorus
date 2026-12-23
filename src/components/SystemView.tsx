import { CheckCircle2, XCircle } from 'lucide-react';
import { useState } from 'react';
import { send, type Run } from '../api';
import type { StudioState } from '../types';
import { Command } from './Setup';
import { Button, Card, Toggle } from './ui';
import { VersionCard } from './UpdateCard';

export function SystemView({ state, run }: { state: StudioState; run: Run }) {
  const [testing, setTesting] = useState(false);
  const { service, limits, stop } = {
    windows: { service: 'Windows UI Automation is available.', limits: 'windows that run as administrator, UAC prompts, or the lock screen', stop: 'Ctrl+Alt+Esc' },
    linux: { service: 'The Linux accessibility service is available.', limits: 'the lock screen, or windows that ask for your system password', stop: 'Ctrl+Alt+Esc' },
    mac: { service: 'The accessibility service of this Mac is available.', limits: 'the lock screen, or windows that ask for your password', stop: 'Ctrl+Option+Esc' },
  }[state.system];
  const ready = state.agents.filter((a) => a.lastStatus === 'ready');
  const checks: [boolean, string, string][] = [
    [true, 'Desktop service', `Version ${state.version}, reachable from this computer only.`],
    [state.desktopAvailable, 'Desktop control', state.desktopNote || service],
    [ready.length > 0, 'Agents', ready.length ? `Ready: ${ready.map((a) => a.name).join(', ')}.` : 'No agent is ready. Set one up under My agents.'],
  ];
  const testAll = async () => {
    setTesting(true);
    await run(Promise.all([...state.agents, ...(state.starters ?? [])].map((a) => send('POST', `/agents/${a.id}/test`))));
    setTesting(false);
  };

  const [program, ...rest] = state.mcpCommand;
  const others = [
    `codex mcp add panechorus -- "${program}" ${rest.join(' ')}`,
    `claude mcp add --scope user panechorus -- "${program}" ${rest.join(' ')}`,
    `gemini mcp add --scope user panechorus "${program}" -- ${rest.join(' ')}`,
    `copilot mcp add panechorus -- "${program}" ${rest.join(' ')}`,
  ];

  return (
    <div className="space-y-5 max-w-3xl">
      <Card title="Status" action={<Button onClick={() => void testAll()} disabled={testing}>{testing ? 'Testing…' : 'Test all agents'}</Button>}>
        <ul className="space-y-3">
          {checks.map(([good, title, detail]) => (
            <li key={title} className="flex items-start gap-3 text-sm">
              {good ? <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0" /> : <XCircle className="h-4 w-4 text-rose-600 shrink-0" />}
              <div>
                <p className="text-sm font-medium">{title}</p>
                <p className="text-slate-500 dark:text-slate-400">{detail}</p>
              </div>
            </li>
          ))}
        </ul>
      </Card>
      <VersionCard state={state} run={run} />
      <Card
        title="Other AI apps"
        action={
          <Toggle
            label="Let other AI apps hand over tasks"
            checked={state.settings.allowOtherApps}
            onChange={(on) => run(send('PUT', '/settings', { settings: { allowOtherApps: on } }))}
          />
        }
      >
        <div className="space-y-2 text-sm text-slate-600 dark:text-slate-300">
          <p>
            Claude Desktop, Cursor and other apps that can start local MCP servers can give tasks to your agents. They cannot approve anything:
            risky steps still wait for you here. Any app on this computer under your user account can use this while it is on.
          </p>
          {state.settings.allowOtherApps && (
            <>
              <p><b>Codex, Claude Code, Gemini or Copilot:</b> type one line in a terminal, then restart the app.</p>
              {others.map((line) => <Command key={line} text={line} />)}
              <p className="pt-2"><b>Claude Desktop:</b> Settings, Developer, Edit Config. <b>Cursor:</b> the file .cursor/mcp.json in your user folder. Add this, then restart it.</p>
              <pre className="overflow-x-auto rounded-lg bg-slate-100 dark:bg-slate-800 px-3 py-2 select-all">
                {JSON.stringify({ mcpServers: { panechorus: { command: state.mcpCommand[0], args: state.mcpCommand.slice(1) } } }, null, 2)}
              </pre>
            </>
          )}
        </div>
      </Card>
      <Card title="Stopping" action={<Button onClick={() => window.confirm('Quit PaneChorus? Your agents stop, too.') && void run(send('POST', '/quit'))}>Quit PaneChorus</Button>}>
        <p className="text-sm text-slate-600 dark:text-slate-300">
          Press <kbd className="font-mono font-semibold">{stop}</kbd> anywhere to stop every agent, or use Stop all at the top of this window.
          If you only close this window, PaneChorus goes on. Open it again to get the window back.
        </p>
      </Card>
      <Card title="Limits to know about">
        <ul className="list-disc pl-4 space-y-1.5 text-sm text-slate-600 dark:text-slate-300">
          <li>Agents cannot use {limits}.</li>
          <li>Agents cannot see or click PaneChorus itself, and cannot fill in password fields.</li>
          <li>Some apps do not support background control. In “Side by side” the agent then asks before it uses your mouse or keyboard for a moment. If you say no, it looks for another way.</li>
          <li>What an agent reads is sent to that agent&apos;s provider. With a local model it stays on this computer.</li>
          <li>Tasks, chat and settings are saved in the .panechorus folder in your user folder.</li>
        </ul>
      </Card>
    </div>
  );
}
