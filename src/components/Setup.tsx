import { ArrowLeft, Check, Copy, CreditCard, HardDrive, KeyRound, Loader2 } from 'lucide-react';
import { useState, type FormEvent, type ReactNode } from 'react';
import { send, type Run } from '../api';
import { AGENT_STATUS, DEFAULT_PERMISSIONS } from '../labels';
import type { AgentProfile, AgentProvider, StudioState } from '../types';
import { Buddy } from './Buddy';
import { Button, INPUT } from './ui';

type Way = 'account' | 'free' | 'key';

const ACCOUNTS: { provider: AgentProvider; name: string; tag: string; plan: string; color: string; install: string; signIn: string; then?: string; app?: string }[] = [
  { provider: 'claude_cli', name: 'Claude', tag: 'ClaudeCode', plan: 'with your Claude plan', color: '#B4532A', install: 'npm install -g @anthropic-ai/claude-code', signIn: 'claude auth login', app: 'Claude' },
  { provider: 'codex_cli', name: 'ChatGPT', tag: 'Codex', plan: 'through Codex', color: '#2F7F73', install: 'npm install -g @openai/codex', signIn: 'codex login', app: 'Codex' },
  { provider: 'gemini_cli', name: 'Gemini', tag: 'GeminiCLI', plan: 'with your Google account', color: '#3B6EA5', install: 'npm install -g @google/gemini-cli', signIn: 'gemini', then: 'Choose “Sign in with Google”.' },
  { provider: 'copilot_cli', name: 'Copilot', tag: 'Copilot', plan: 'with your GitHub account', color: '#7256A8', install: 'npm install -g @github/copilot', signIn: 'copilot login' },
  { provider: 'opencode_cli', name: 'OpenCode', tag: 'OpenCode', plan: 'with any service you connected to it', color: '#5A5048', install: 'npm install -g opencode-ai', signIn: 'opencode auth login' },
  { provider: 'hermes_cli', name: 'Hermes', tag: 'Hermes', plan: 'with the model you chose in it', color: '#8A5A00', install: 'pip install hermes-agent', signIn: 'hermes model', then: 'Choose a service and a model.' },
];
const KEYS: { provider: AgentProvider; name: string; color: string; model: string; endpoint: string; envVarName: string; vision: boolean; where: string }[] = [
  { provider: 'anthropic', name: 'Claude', color: '#B4532A', model: 'claude-opus-5-6', endpoint: '', envVarName: 'ANTHROPIC_API_KEY', vision: true, where: 'platform.claude.com' },
  { provider: 'gemini', name: 'Gemini', color: '#3B6EA5', model: 'gemini-3.8-flash', endpoint: '', envVarName: 'GEMINI_API_KEY', vision: true, where: 'aistudio.google.com' },
];
const BASE = { accountLabel: '', notes: '', model: 'default', endpoint: '', envVarName: '', supportsVision: false, permissions: DEFAULT_PERMISSIONS };
/** From demo/model_check.py compare: these did all of its tasks. The others it tried are in the README. */
const LOCAL_MODELS = [
  { id: 'qwen2.5:1.5b', name: 'Light', size: '1 GB', by: 'Alibaba Qwen', says: 'A good start for almost any computer.' },
  { id: 'granite4:3b', name: 'Balanced', size: '2 GB', by: 'IBM Granite', says: 'For computers with some memory to spare.' },
  { id: 'gemma4:e2b', name: 'Strong', size: '5 GB', by: 'Google Gemma', says: 'Fast answers, but large. For computers with much memory.' },
];

/** The first start, for somebody who never did this: three ways, one choice, and a check that is real. */
export function Setup({ state, run, onMore }: { state: StudioState; run: Run; onMore: () => void }) {
  const [way, setWay] = useState<Way | null>(null);
  const [checking, setChecking] = useState('');
  const [local, setLocal] = useState(LOCAL_MODELS[0].id);
  const find = (provider: AgentProvider) =>
    [...state.agents, ...(state.starters ?? [])].find((a) => a.provider === provider && (provider !== 'openai_compatible' || a.endpoint.includes(':11434')));

  /** The official program shows its own sign-in. The agent is made first, if there is none yet. */
  const signIn = (provider: AgentProvider, fresh: Partial<AgentProfile>) =>
    run((async () => {
      const id = find(provider)?.id ?? ((await send('PUT', '/agents', { ...BASE, provider, shortTag: fresh.name, ...fresh })) as { id: string }).id;
      await send('POST', `/agents/${id}/signin`);
    })());

  const check = async (provider: AgentProvider, fresh: Partial<AgentProfile>, key = '') => {
    setChecking(provider);
    await run((async () => {
      const known = find(provider);
      const id = known?.id ?? ((await send('PUT', '/agents', { ...BASE, shortTag: fresh.name, provider, ...fresh })) as { id: string }).id;
      const { status } = (await (key ? send('PUT', `/agents/${id}/key`, { key }) : send('POST', `/agents/${id}/test`))) as { status: string };
      if (status === 'ready' && known?.lastStatus !== 'ready') {
        await send('POST', `/agents/${id}/introduce`);
      }
    })());
    setChecking('');
  };

  const getLocal = () =>
    run((async () => {
      const id = find('openai_compatible')?.id
        ?? ((await send('PUT', '/agents', { ...BASE, provider: 'openai_compatible', name: 'Local', shortTag: 'Local', model: local, endpoint: 'http://127.0.0.1:11434/v1', cursorColor: '#2F7F73' })) as { id: string }).id;
      await send('POST', `/agents/${id}/download`, { model: local });
    })());
  const coming = state.download && !state.download.error ? state.download : null;

  return (
    <section aria-label="First start" className="pop-in rounded-3xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm p-6 sm:p-8">
      <div className="flex items-center gap-4">
        <Buddy color="#B4532A" mood={way ? 'thinking' : 'asking'} size={72} />
        <div>
          <h2 className="text-xl font-bold">{way ? 'Good choice. Nearly there.' : state.agents.some((a) => a.lastStatus === 'ready') ? 'Who else should help you?' : 'Hi! Let’s wake up your first agent.'}</h2>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">
            {way ? 'Follow the steps, then press Check.' : 'An agent needs an AI model to think with. Which one do you want to use?'}
          </p>
        </div>
      </div>

      {!way && (
        <div className="mt-6 grid md:grid-cols-3 gap-4">
          <Choice icon={<CreditCard />} title="An account I already have" text="Claude, ChatGPT, Gemini, Copilot, OpenCode or Hermes. Uses the plan you already pay for." onClick={() => setWay('account')} />
          <Choice icon={<HardDrive />} title="Free, on this computer" text="Private, and works without internet. Best with a newer computer." onClick={() => setWay('free')} />
          <Choice icon={<KeyRound />} title="An API key" text="For people who have a key. You pay the provider for what you use." onClick={() => setWay('key')} />
        </div>
      )}

      {way === 'account' && (
        <div className="mt-6 space-y-3">
          <p className="text-sm text-slate-600 dark:text-slate-300">
            Your own plan does the thinking, through the official program of each service, and you do everything else here. Your password stays
            with them. Check that your plan allows this use.
          </p>
          {ACCOUNTS.map((a) => (
            <Account key={a.provider} account={a} agent={find(a.provider)} busy={checking === a.provider}
              onCheck={() => void check(a.provider, { name: a.name, shortTag: a.tag, cursorColor: a.color })}
              onSignIn={() => void signIn(a.provider, { name: a.name, shortTag: a.tag, cursorColor: a.color })} />
          ))}
        </div>
      )}

      {way === 'free' && (
        <ol className="mt-6 space-y-4 text-sm">
          <Step number={1}>Install <a href="https://ollama.com/download" target="_blank" rel="noreferrer" className="underline font-semibold">Ollama</a>. It runs the model on your computer.</Step>
          <Step number={2}>
            Choose a model. All three are open, free, and stay on this computer.
            <div role="radiogroup" aria-label="Model" className="mt-2 grid gap-2 sm:grid-cols-3">
              {LOCAL_MODELS.map((m) => (
                <label key={m.id} className={`cursor-pointer rounded-xl border-2 p-3 transition has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-brand ${local === m.id ? 'border-brand bg-brand/10' : 'border-slate-200 dark:border-slate-700 hover:border-slate-400'}`}>
                  <input type="radio" name="local-model" className="sr-only" checked={local === m.id} onChange={() => setLocal(m.id)} />
                  <b className="text-base">{m.name}</b> <span className="text-slate-600 dark:text-slate-300">{m.size}</span>
                  <span className="mt-0.5 block">{m.says}</span>
                  <span className="mt-1 block text-slate-500 dark:text-slate-400">{m.by}, {m.id}</span>
                </label>
              ))}
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-3">
              <Button variant="primary" disabled={Boolean(coming)} onClick={() => void getLocal()}>{coming ? `Downloading… ${coming.percent}%` : 'Download'}</Button>
              {coming && <progress aria-label="Download" max={100} value={coming.percent} className="h-2 flex-1 accent-brand" />}
              {state.download?.error && <span role="alert" className="text-rose-700 dark:text-rose-300">{state.download.error}</span>}
            </div>
          </Step>
          <Step number={3}>
            <Result agent={find('openai_compatible')} help="Ollama does not answer. Install it, open it once, then check again." busy={checking === 'openai_compatible'}
              onCheck={() => void check('openai_compatible', { name: 'Local', model: local, endpoint: 'http://127.0.0.1:11434/v1', cursorColor: '#2F7F73' })} />
          </Step>
        </ol>
      )}

      {way === 'key' && <KeyForm find={find} busy={checking} onSave={(k, key) => void check(k.provider, { name: k.name, model: k.model, envVarName: k.envVarName, supportsVision: k.vision, cursorColor: k.color }, key)} onMore={onMore} />}

      {way && (
        <button type="button" onClick={() => setWay(null)} className="mt-6 inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 dark:text-slate-300 hover:underline">
          <ArrowLeft className="h-4 w-4" /> Choose something else
        </button>
      )}
    </section>
  );
}

function Choice({ icon, title, text, onClick }: { icon: ReactNode; title: string; text: string; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="group flex flex-col items-start text-left rounded-2xl border-2 border-slate-200 dark:border-slate-700 p-5 transition hover:-translate-y-0.5 hover:border-brand hover:shadow-md focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
    >
      <span className="inline-grid h-11 w-11 place-items-center rounded-xl bg-brand/10 text-brand dark:text-brand-soft transition group-hover:scale-110">{icon}</span>
      <span className="mt-3 block text-base font-semibold">{title}</span>
      <span className="mt-1 block text-sm text-slate-600 dark:text-slate-300">{text}</span>
    </button>
  );
}

function Step({ number, children }: { number: number; children: ReactNode }) {
  return (
    <li className="flex gap-3">
      <span className="h-7 w-7 shrink-0 rounded-full bg-brand text-white font-bold grid place-items-center">{number}</span>
      <div className="min-w-0 flex-1 pt-1">{children}</div>
    </li>
  );
}

export function Command({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <span className="mt-1.5 flex items-center gap-2 rounded-xl bg-slate-900 text-slate-100 pl-3 pr-1 py-1">
      <code className="flex-1 min-w-0 overflow-x-auto whitespace-nowrap text-sm">{text}</code>
      <button
        type="button"
        aria-label={`Copy ${text}`}
        onClick={() => void navigator.clipboard.writeText(text).then(() => {
          setCopied(true);
          window.setTimeout(() => setCopied(false), 1500);
        })}
        className="h-8 w-8 shrink-0 grid place-items-center rounded-lg hover:bg-white/10"
      >
        {copied ? <Check className="h-4 w-4 text-emerald-400" /> : <Copy className="h-4 w-4" />}
      </button>
    </span>
  );
}

function Result({ agent, busy, onCheck, help }: { agent?: AgentProfile; busy: boolean; onCheck: () => void; help?: string }) {
  return (
    <span className="flex flex-wrap items-center gap-3">
      <Button variant="primary" onClick={onCheck} disabled={busy}>
        {busy && <Loader2 className="h-4 w-4 animate-spin" />} {busy ? 'Checking…' : 'Check'}
      </Button>
      {agent && agent.lastStatus !== 'unknown' && (
        <span className="text-sm min-w-0" aria-live="polite">
          <b className={AGENT_STATUS[agent.lastStatus].tone}>{AGENT_STATUS[agent.lastStatus].label}</b> {(agent.lastStatus === 'offline' && help) || agent.lastMessage}
        </span>
      )}
    </span>
  );
}

function Account({ account, agent, busy, onCheck, onSignIn }: {
  account: (typeof ACCOUNTS)[number]; agent?: AgentProfile; busy: boolean; onCheck: () => void; onSignIn: () => void;
}) {
  return (
    <details className="group rounded-2xl border border-slate-200 dark:border-slate-700 px-4">
      <summary className="flex cursor-pointer list-none items-center gap-3 py-3">
        <Buddy color={account.color} mood={agent?.lastStatus === 'ready' ? 'idle' : 'away'} size={40} />
        <span className="flex-1 min-w-0">
          <b className="block text-base">{account.name}</b>
          <span className="block text-sm text-slate-600 dark:text-slate-300">{account.plan}</span>
        </span>
        <span className={`text-sm font-semibold ${agent?.lastStatus === 'ready' ? 'text-emerald-700 dark:text-emerald-400' : 'text-brand dark:text-brand-soft'}`}>
          {agent?.lastStatus === 'ready' ? 'Found' : <span className="group-open:hidden">Set up</span>}
        </span>
      </summary>
      <ol className="space-y-4 pb-4 text-sm">
        {account.app && (
          <p className="rounded-xl bg-brand/10 px-3.5 py-2.5">
            Do you have the {account.app} desktop app? Then try Check straight away: PaneChorus looks for the engine inside it, and uses its updates too.
          </p>
        )}
        <Step number={1}>
          Install its engine, in a terminal. This needs <a href="https://nodejs.org" target="_blank" rel="noreferrer" className="underline">Node.js</a>.
          <Command text={account.install} />
        </Step>
        <Step number={2}>
          <Button onClick={onSignIn}>Sign in</Button> <span className="ml-1">{account.then ?? 'Your browser opens the page of the service.'}</span>
          <details className="mt-2 text-slate-600 dark:text-slate-300">
            <summary className="cursor-pointer">Nothing opens?</summary>
            Type this in a terminal:<Command text={account.signIn} />
          </details>
        </Step>
        <Step number={3}><Result agent={agent} busy={busy} onCheck={onCheck} /></Step>
      </ol>
    </details>
  );
}

function KeyForm({ find, busy, onSave, onMore }: {
  find: (provider: AgentProvider) => AgentProfile | undefined;
  busy: string;
  onSave: (kind: (typeof KEYS)[number], key: string) => void;
  onMore: () => void;
}) {
  const [kind, setKind] = useState(KEYS[0]);
  const [key, setKey] = useState('');
  const agent = find(kind.provider);
  return (
    <form className="mt-6 space-y-4 max-w-xl" onSubmit={(e: FormEvent) => { e.preventDefault(); if (key.trim()) onSave(kind, key.trim()); }}>
      <div role="group" aria-label="Service" className="flex flex-wrap gap-2">
        {KEYS.map((k) => (
          <Button key={k.provider} aria-pressed={k === kind} variant={k === kind ? 'dark' : 'outline'} onClick={() => setKind(k)}>{k.name}</Button>
        ))}
        <Button onClick={onMore}>OpenAI and others…</Button>
      </div>
      <label className="block text-sm">
        <span className="font-medium">Your key from {kind.where}</span>
        <input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} className={`${INPUT} mt-1.5`} />
        <span className="mt-1.5 block text-slate-500 dark:text-slate-400">It is saved in this computer&apos;s own password store.</span>
      </label>
      <Button type="submit" variant="primary" disabled={!key.trim() || busy !== ''}>{busy ? 'Checking…' : 'Save and check'}</Button>
      {agent && !['unknown', 'unconfigured'].includes(agent.lastStatus) && (
        <p className="text-sm" aria-live="polite"><b className={AGENT_STATUS[agent.lastStatus].tone}>{AGENT_STATUS[agent.lastStatus].label}</b> {agent.lastMessage}</p>
      )}
    </form>
  );
}
