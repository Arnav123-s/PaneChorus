import { Copy, MousePointer2, MousePointerBan, Pause, Pencil, PawPrint, Play, PlugZap, Plus, Star, Trash2, X } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { send, type Run } from '../api';
import { AGENT_STATUS, CURSOR_PALETTE, DEFAULT_PERMISSIONS, filterAgents, isActive, moodOf, originOf, PROVIDER_LABELS, RANK_LABELS, tagFollows, tagOf } from '../labels';
import type { AgentPermissions, AgentProfile, AgentProvider, Rank, RoutingConfig, StudioState } from '../types';
import { Buddy, CursorPicker, newLook, PetPicker } from './Buddy';
import { Setup } from './Setup';
import { Button, Card, Field, IconButton, INPUT, More, Segmented, Toggle } from './ui';

type Draft = Omit<AgentProfile, 'id' | 'isDefault' | 'lastStatus' | 'lastMessage' | 'lastCheckedAt'> & { id?: string };

const PRESETS: Record<AgentProvider, Partial<Draft>> = {
  openai_compatible: { model: 'qwen2.5:1.5b', endpoint: 'http://127.0.0.1:11434/v1', envVarName: '', supportsVision: false },
  gemini: { model: 'gemini-3.8-flash', endpoint: '', envVarName: 'GEMINI_API_KEY', supportsVision: true },
  anthropic: { model: 'claude-opus-5-6', endpoint: '', envVarName: 'ANTHROPIC_API_KEY', supportsVision: true },
  codex_cli: { model: 'default', endpoint: '', envVarName: '', supportsVision: false },
  claude_cli: { model: 'default', endpoint: '', envVarName: '', supportsVision: false },
  gemini_cli: { model: 'default', endpoint: '', envVarName: '', supportsVision: false },
  copilot_cli: { model: 'default', endpoint: '', envVarName: '', supportsVision: false },
  opencode_cli: { model: 'default', endpoint: '', envVarName: '', supportsVision: false },
  hermes_cli: { model: 'default', endpoint: '', envVarName: '', supportsVision: false },
};

/** Services that speak the OpenAI format: name, address, usual key variable. */
const SERVICES: [string, string, string][] = [
  ['Ollama', 'http://127.0.0.1:11434/v1', ''],
  ['LM Studio', 'http://127.0.0.1:1234/v1', ''],
  ['OpenAI', 'https://api.openai.com/v1', 'OPENAI_API_KEY'],
  ['OpenRouter', 'https://openrouter.ai/api/v1', 'OPENROUTER_API_KEY'],
  ['Groq', 'https://api.groq.com/openai/v1', 'GROQ_API_KEY'],
  ['Mistral', 'https://api.mistral.ai/v1', 'MISTRAL_API_KEY'],
  ['DeepSeek', 'https://api.deepseek.com/v1', 'DEEPSEEK_API_KEY'],
  ['xAI', 'https://api.x.ai/v1', 'XAI_API_KEY'],
];

const EMPTY: Draft = {
  name: '', shortTag: '', accountLabel: '', pet: 'cat', cursor: 'pet', cursorColor: CURSOR_PALETTE[0], provider: 'openai_compatible', notes: '',
  model: 'qwen2.5:1.5b', endpoint: 'http://127.0.0.1:11434/v1', envVarName: '', supportsVision: false, permissions: DEFAULT_PERMISSIONS,
};

const PERMISSIONS: [keyof AgentPermissions, string][] = [
  ['readScreen', 'See open windows and read the one it works in'],
  ['virtualInput', 'Click, type, open apps and run commands'],
  ['groupDiscuss', 'Speak in chats with you'],
  ['messageAgents', 'Message other agents while working, and get their messages'],
  ['proactiveSuggest', 'Suggest tasks when you ask for ideas'],
  ['delegateTasks', 'Split a goal between agents'],
  ['requireConfirmRisky', 'Always ask before risky steps'],
];

const ROUTES: [keyof RoutingConfig, string, string][] = [
  ['visionAgentId', 'Everyday tasks', 'Writing, looking things up, using apps.'],
  ['terminalAgentId', 'Commands and system questions', 'Files, services and commands.'],
  ['safetyReviewAgentId', 'Second opinion', 'Comments on risky steps before you decide. It cannot approve them.'],
];

export function AgentsView({ state, run }: { state: StudioState; run: Run }) {
  const [kind, setKind] = useState<'all' | 'key' | 'cli'>('all');
  const [query, setQuery] = useState('');
  const [draft, setDraft] = useState<Draft | null>(null);
  const [testing, setTesting] = useState('');
  const [choosing, setChoosing] = useState('');
  const [deleting, setDeleting] = useState('');
  const usual = state.agents.find((a) => a.isDefault);
  const [connecting, setConnecting] = useState(false);
  const visible = filterAgents(state.agents, kind, query);
  const fresh = { ...EMPTY, ...newLook(state.agents) };
  const unnamed = state.agents.filter((a) => a.lastStatus === 'ready' && !a.namedBy).length;

  const test = async (id: string) => {
    setTesting(id);
    await run(send('POST', `/agents/${id}/test`));
    setTesting('');
  };

  const introduce = async (id: string) => {
    setChoosing(id);
    await run(send('POST', `/agents/${id}/introduce`));
    setChoosing('');
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        {state.agents.length > 3 ? <Segmented label="Type" value={kind} onChange={setKind} options={[['all', 'All'], ['key', 'Models and keys'], ['cli', 'My accounts']]} /> : <span />}
        <div className="flex flex-wrap gap-2">
          {state.agents.length > 3 && <input type="search" aria-label="Search agents" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search" className={`${INPUT} !h-10 !w-44`} />}
          {unnamed > 0 && (
            <Button
              disabled={choosing !== ''}
              title="Each agent that is ready and has no name of its own yet is asked one short question."
              onClick={async () => {
                setChoosing('all');
                await run(send('POST', '/agents/introduce'));
                setChoosing('');
              }}
            >
              <PawPrint className="h-4 w-4" /> {choosing === 'all' ? 'Choosing…' : unnamed === 1 ? 'Let it pick a name' : 'Let them pick names'}
            </Button>
          )}
          <Button onClick={() => setDraft(fresh)}>
            <Plus className="h-4 w-4" /> Add by hand
          </Button>
          <Button variant="primary" aria-expanded={connecting} onClick={() => setConnecting((c) => !c)}>
            <PlugZap className="h-4 w-4" /> Connect an account
          </Button>
        </div>
      </div>
      {(connecting || state.agents.length === 0) && <Setup state={state} run={run} onMore={() => setDraft(fresh)} />}

      {state.agents.length > 0 && <Card className="!p-0 !overflow-visible divide-y divide-slate-100 dark:divide-slate-800">
        {visible.length === 0 && <p className="p-6 text-sm text-center text-slate-500">No agent matches.</p>}
        {visible.map((agent) => {
          const status = AGENT_STATUS[agent.lastStatus];
          return (
            <div key={agent.id} className="p-4 flex flex-col md:flex-row md:items-center gap-3 md:gap-5 text-sm">
              <div className="flex items-start gap-3 md:w-72 min-w-0">
                <Buddy agentId={agent.id} color={agent.cursorColor} size={44} name={agent.name} mood={moodOf(state.tasks.find((t) => t.agentId === agent.id && isActive(t)), agent)} />
                <div className="min-w-0">
                  <p className="text-base font-semibold truncate">{agent.name}</p>
                  {agent.isDefault && state.agents.length > 1 && <p className="my-0.5 inline-flex items-center gap-1 rounded-full bg-brand/15 px-2 py-0.5 text-xs font-semibold text-brand dark:text-brand-soft"><Star className="h-3 w-3" /> Usually works for you</p>}
                  <p className="text-slate-500 dark:text-slate-400 truncate">{PROVIDER_LABELS[agent.provider]}</p>
                  <p className="text-xs text-slate-500 dark:text-slate-400 truncate">{originOf(agent)}</p>
                  {agent.nicknames?.length ? <p className="text-xs text-slate-500 dark:text-slate-400 truncate">Also as {agent.nicknames.join(', ')}</p> : null}
                </div>
              </div>
              <div className="flex-1 min-w-0">
                <p className={`font-semibold ${status.tone}`}>{testing === agent.id ? 'Checking…' : choosing === agent.id ? 'Choosing a name…' : agent.paused ? `${status.label}, paused` : status.label}</p>
                <p className="text-slate-500 dark:text-slate-400 break-words">{agent.lastMessage || agent.notes}</p>
              </div>
              <div className="flex items-center gap-1">
                {deleting === agent.id ? (
                  <>
                    <Button onClick={() => setDeleting('')}>Keep</Button>
                    <Button variant="danger" onBlur={() => setDeleting('')} autoFocus onClick={() => run(send('DELETE', `/agents/${agent.id}`))}>
                      Delete {agent.name}
                    </Button>
                  </>
                ) : (
                  <>
                    <Button onClick={() => void test(agent.id)} disabled={testing !== ''}>Check</Button>
                    <Button aria-label={`Edit ${agent.name}`} onClick={() => setDraft(agent)}><Pencil className="h-3.5 w-3.5" /> Edit</Button>
                    <IconButton
                      label={agent.paused ? `Resume ${agent.name}` : `Pause ${agent.name}`}
                      onClick={() => run(send('POST', `/agents/${agent.id}/pause`, { paused: !agent.paused }))}
                    >
                      {agent.paused ? <Play className="h-4 w-4" /> : <Pause className="h-4 w-4" />}
                    </IconButton>
                    <More
                      label={`More for ${agent.name}`}
                      items={[
                        ...(agent.isDefault ? [] : [{ icon: <Star className="h-4 w-4" />, text: 'Let it usually work for me', onClick: () => void run(send('POST', `/agents/${agent.id}/default`)) }]),
                        ...(agent.lastStatus === 'ready' ? [{ icon: <PawPrint className="h-4 w-4" />, text: 'Let it choose its name and pet', disabled: choosing !== '', onClick: () => void introduce(agent.id) }] : []),
                        {
                          icon: agent.showPointer === false ? <MousePointer2 className="h-4 w-4" /> : <MousePointerBan className="h-4 w-4" />,
                          text: agent.showPointer === false ? 'Show its pointer' : 'Hide its pointer',
                          onClick: () => void run(send('POST', `/agents/${agent.id}/pointer`, { shown: agent.showPointer === false })),
                        },
                        {
                          icon: <Copy className="h-4 w-4" />, text: 'Make a copy',
                          onClick: () => setDraft({ ...agent, ...newLook(state.agents), id: undefined, name: `${agent.name.slice(0, 44)} 2`, shortTag: `${agent.shortTag.slice(0, 13)}2` }),
                        },
                        ...(state.agents.length + (state.starters?.length ?? 0) > 1 ? [{ icon: <Trash2 className="h-4 w-4" />, text: 'Delete', danger: true, onClick: () => window.setTimeout(() => setDeleting(agent.id)) }] : []),
                      ]}
                    />
                  </>
                )}
              </div>
            </div>
          );
        })}
      </Card>}

      {state.agents.length > 1 && <Card title="Who does what" hint="Only for tasks that you give to “Whoever fits best”.">
        <div className="grid sm:grid-cols-3 gap-4">
          {ROUTES.map(([key, label, hint]) => (
            <Field key={key} label={label} hint={hint}>
              <select value={state.routing[key]} onChange={(e) => run(send('PUT', '/settings', { routing: { [key]: e.target.value } }))} className={INPUT}>
                <option value="">{key === 'safetyReviewAgentId' ? 'Nobody' : `${usual?.name ?? 'Whoever is ready'} (as usual)`}</option>
                {state.agents.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </select>
            </Field>
          ))}
        </div>
      </Card>}

      {draft && <AgentForm initial={draft} rooms={Boolean(state.rooms)} onClose={() => setDraft(null)} />}
    </div>
  );
}

function AgentForm({ initial, rooms, onClose }: { initial: Draft; rooms: boolean; onClose: () => void }) {
  const [form, setForm] = useState(initial);
  const [key, setKey] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [follows, setFollows] = useState(!initial.id || tagFollows(initial.name, initial.shortTag));
  const [offered, setOffered] = useState<string[]>([]);
  const set = (values: Partial<Draft>) => setForm((f) => ({ ...f, ...values }));
  const cli = form.provider.endsWith('_cli');
  /** The models of the saved service, fetched now, so that new ones are in the list on the day they appear. */
  const look = async () => {
    if (!form.id || cli || offered.length || form.provider !== initial.provider || form.endpoint !== initial.endpoint) return;
    setOffered(((await send('GET', `/agents/${form.id}/models`).catch(() => [])) as string[]));
  };

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setError('');
    try {
      const { id } = (await send('PUT', '/agents', form)) as { id: string };
      set({ id }); // if saving the key fails, a retry updates this agent instead of adding another
      await (key ? send('PUT', `/agents/${id}/key`, { key }) : send('POST', `/agents/${id}/test`));
      onClose();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
      setSaving(false);
    }
  };

  return (
    <div role="dialog" aria-modal="true" aria-labelledby="agent-form-title" onKeyDown={(e) => e.key === 'Escape' && onClose()} className="fixed inset-0 z-50 !m-0 grid place-items-center p-4 bg-slate-950/50">
      <form onSubmit={save} className="w-full max-w-xl max-h-full overflow-y-auto rounded-2xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-2xl">
        <div className="px-5 py-4 flex items-center justify-between border-b border-slate-200 dark:border-slate-800">
          <h2 id="agent-form-title" className="text-sm font-semibold">{initial.id ? `Edit ${initial.name}` : 'Add agent'}</h2>
          <IconButton label="Close" onClick={onClose}>
            <X className="h-4 w-4" />
          </IconButton>
        </div>
        <div className="p-5 grid sm:grid-cols-2 gap-4">
          <Field label="Name">
            <input required autoFocus maxLength={48} value={form.name} onChange={(e) => set({ name: e.target.value, ...(follows && { shortTag: tagOf(e.target.value) }) })} className={INPUT} />
          </Field>
          <Field label="Name on its cursor">
            <input maxLength={14} value={form.shortTag} onChange={(e) => { setFollows(false); set({ shortTag: e.target.value }); }} className={INPUT} />
          </Field>
          <Field label="Provider">
            <select
              value={form.provider}
              onChange={(e) => {
                const provider = e.target.value as AgentProvider;
                set({ provider, ...PRESETS[provider] });
              }}
              className={INPUT}
            >
              {Object.entries(PROVIDER_LABELS).map(([id, label]) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Model" hint={cli ? '“default” always uses the newest model your plan gives you there.' : offered.length ? `Your service offers ${offered.length} right now. Clear the field to see them all.` : undefined}>
            <input required list="models" value={form.model} onFocus={() => void look()} onChange={(e) => set({ model: e.target.value })} className={`${INPUT} font-mono`} />
            <datalist id="models">{offered.map((name) => <option key={name} value={name} />)}</datalist>
          </Field>
          {form.provider === 'openai_compatible' && (
            <div className="sm:col-span-2 space-y-2">
              <div role="group" aria-label="Fill in the address of" className="flex flex-wrap gap-1.5">
                {SERVICES.map(([name, endpoint, envVarName]) => (
                  <Button key={name} aria-pressed={form.endpoint === endpoint} onClick={() => set({ endpoint, envVarName })}>
                    {name}
                  </Button>
                ))}
              </div>
              <Field label="Address" hint="Any service that speaks the OpenAI format. Type the model name it uses. Changing the address removes the saved key.">
                <input required value={form.endpoint} onChange={(e) => set({ endpoint: e.target.value })} className={`${INPUT} font-mono`} />
              </Field>
            </div>
          )}
          {cli ? (
            <p className="sm:col-span-2 text-sm text-slate-500 dark:text-slate-400">
              Uses the official command-line app with the account you are signed in to. Install it and sign in there first, and
              check that your plan allows this use.
            </p>
          ) : (
            <>
              <Field label="API key" hint="Saved in your system's password store. Leave empty to keep the current one.">
                <input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} className={INPUT} />
              </Field>
              <Field label="Or environment variable" hint="Used instead of the saved key when it is set.">
                <input value={form.envVarName} onChange={(e) => set({ envVarName: e.target.value.toUpperCase() })} className={`${INPUT} font-mono`} />
              </Field>
            </>
          )}
          <div className="sm:col-span-2">
            <Field label="What it is good at" hint="Other agents read this when splitting a goal.">
              <input maxLength={500} value={form.notes} onChange={(e) => set({ notes: e.target.value })} className={INPUT} />
            </Field>
          </div>
          <div className="sm:col-span-2">
            <Field label="Rank" hint="Higher ranks lead lower ones and can answer their permission requests. You choose which ones in Settings.">
              <select value={form.rank ?? 'helper'} onChange={(e) => set({ rank: e.target.value as Rank })} className={INPUT}>
                {Object.entries(RANK_LABELS).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
              </select>
            </Field>
          </div>
          <div className="sm:col-span-2">
            <p className="text-sm font-medium mb-1.5">Where it works</p>
            <Segmented
              label="Where it works" value={rooms ? form.desktop ?? 'mine' : 'mine'} onChange={(desktop) => rooms && set({ desktop })}
              options={rooms ? [['mine', 'On my desktop'], ['own', 'On its own desktop'], ['team', 'On the agents’ desktop']] : [['mine', 'On my desktop']]}
            />
            <p className="mt-1.5 text-sm text-slate-500 dark:text-slate-400">
              {!rooms ? 'This system does not let PaneChorus open separate desktops.'
                : (form.desktop ?? 'mine') === 'mine' ? 'You see its windows and its cursor next to yours.'
                : 'Apps it opens go to a separate desktop, and you stay on yours. Look in at any time from Home. Apps you already had open stay where they are.'}
            </p>
          </div>
          <fieldset className="sm:col-span-2">
            <legend className="text-sm font-medium mb-1.5">Pet</legend>
            <PetPicker value={form.pet ?? 'cat'} color={form.cursorColor} onChange={(pet) => set({ pet })} />
          </fieldset>
          <fieldset className="sm:col-span-2">
            <legend className="text-sm font-medium mb-1.5">Cursor on the screen</legend>
            <CursorPicker value={form.cursor ?? 'pet'} pet={form.pet ?? 'cat'} color={form.cursorColor} onChange={(cursor) => set({ cursor })} />
          </fieldset>
          <fieldset className="sm:col-span-2 flex items-center gap-2">
            <legend className="text-sm font-medium mb-1.5">Color</legend>
            {CURSOR_PALETTE.map((color) => (
              <button
                key={color}
                type="button"
                aria-label={`Color ${color}`}
                aria-pressed={form.cursorColor === color}
                onClick={() => set({ cursorColor: color })}
                style={{ backgroundColor: color }}
                className={`h-7 w-7 rounded-full ring-offset-2 dark:ring-offset-slate-900 ${form.cursorColor === color ? 'ring-2 ring-slate-900 dark:ring-white' : ''}`}
              />
            ))}
          </fieldset>
          <fieldset className="sm:col-span-2 space-y-2.5">
            <legend className="text-sm font-medium mb-2">Allowed to</legend>
            {PERMISSIONS.map(([id, label]) => (
              <div key={id} className="flex items-center justify-between gap-3 text-sm">
                {label}
                <Toggle label={label} checked={form.permissions[id]} onChange={(on) => set({ permissions: { ...form.permissions, [id]: on } })} />
              </div>
            ))}
            {!cli && (
              <div className="flex items-center justify-between gap-3 text-sm">
                This model understands pictures
                <Toggle label="This model understands pictures" checked={form.supportsVision} onChange={(supportsVision) => set({ supportsVision })} />
              </div>
            )}
          </fieldset>
          {error && <p role="alert" className="sm:col-span-2 text-sm text-rose-700 dark:text-rose-400">{error}</p>}
        </div>
        <div className="px-5 py-4 flex justify-end gap-2 border-t border-slate-200 dark:border-slate-800">
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={saving}>{saving ? 'Saving…' : 'Save and check'}</Button>
        </div>
      </form>
    </div>
  );
}
