import {
  Check,
  Copy,
  Pencil,
  Plus,
  Search,
  Trash2,
  X,
} from 'lucide-react';
import { useState } from 'react';
import type {
  AgentAuthMode,
  AgentConnectionState,
  AgentPermissions,
  AgentProfile,
  AgentProvider,
  EfficiencySettings,
  RoutingConfig,
} from '../types';
import { AUTH_MODE_LABELS, CURSOR_PALETTE, DEFAULT_PERMISSIONS, PROVIDER_LABELS } from '../data/defaults';
import { filterAgents, shouldSkipProbe, validateAgentConfig } from '../utils/agentLogic';

interface AgentsViewProps {
  agents: AgentProfile[];
  routing: RoutingConfig;
  efficiency: EfficiencySettings;
  onUpdateRouting: (routing: RoutingConfig) => void;
  onSaveAgent: (agent: AgentProfile) => void;
  onDeleteAgent: (id: string) => void;
  onSetDefault: (id: string) => void;
  onDuplicateAgent: (agent: AgentProfile) => void;
  onUpdateAgentStatus: (id: string, status: AgentConnectionState, message: string, checkedAt?: string) => void;
}

const DEFAULT_FORM = {
  name: '',
  shortTag: '',
  accountLabel: 'Personal account',
  cursorColor: CURSOR_PALETTE[0],
  provider: 'local_ollama' as AgentProvider,
  model: 'qwen2.5vl:7b',
  endpoint: 'http://localhost:11434/v1',
  subscriptionLabel: 'Local GPU / Free',
  authMode: 'none' as AgentAuthMode,
  envVarName: '',
  supportsVision: true,
  supportsDirectControl: true,
  supportsVoice: false,
  notes: '',
  permissions: { ...DEFAULT_PERMISSIONS } as AgentPermissions,
};

function statusLabel(status?: AgentConnectionState): { text: string; tone: string } {
  switch (status) {
    case 'ready':
      return { text: 'Ready (warm)', tone: 'text-emerald-700 dark:text-emerald-400' };
    case 'bridge_required':
      return { text: 'Needs Windows Bridge', tone: 'text-slate-600 dark:text-slate-300' };
    case 'unconfigured':
      return { text: 'Unconfigured', tone: 'text-amber-700 dark:text-amber-400' };
    case 'offline':
    case 'error':
      return { text: 'Unreachable', tone: 'text-rose-700 dark:text-rose-400' };
    default:
      return { text: 'Not tested', tone: 'text-slate-500 dark:text-slate-400' };
  }
}

export function AgentsView({
  agents,
  routing,
  efficiency,
  onUpdateRouting,
  onSaveAgent,
  onDeleteAgent,
  onSetDefault,
  onDuplicateAgent,
  onUpdateAgentStatus,
}: AgentsViewProps) {
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState<'all' | 'subscription' | 'local' | 'builtin'>('all');
  const [testingId, setTestingId] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [form, setForm] = useState(DEFAULT_FORM);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [pendingDeleteId, setPendingDeleteId] = useState<string | null>(null);

  const visibleAgents = filterAgents(agents, query, category);

  const openAdd = () => {
    setEditingId(null);
    setForm({
      ...DEFAULT_FORM,
      cursorColor: CURSOR_PALETTE[agents.length % CURSOR_PALETTE.length],
      permissions: { ...DEFAULT_PERMISSIONS },
    });
    setErrors({});
    setModalOpen(true);
  };

  const openEdit = (agent: AgentProfile) => {
    setEditingId(agent.id);
    setForm({
      name: agent.name,
      shortTag: agent.shortTag,
      accountLabel: agent.accountLabel,
      cursorColor: agent.cursorColor,
      provider: agent.provider,
      model: agent.model,
      endpoint: agent.endpoint,
      subscriptionLabel: agent.subscriptionLabel,
      authMode: agent.authMode,
      envVarName: agent.envVarName ?? '',
      supportsVision: agent.supportsVision,
      supportsDirectControl: agent.supportsDirectControl,
      supportsVoice: agent.supportsVoice,
      notes: agent.notes,
      permissions: { ...agent.permissions },
    });
    setErrors({});
    setModalOpen(true);
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const validation = validateAgentConfig({
      name: form.name,
      provider: form.provider,
      model: form.model,
      endpoint: form.endpoint,
      subscriptionLabel: form.subscriptionLabel,
      authMode: form.authMode,
      envVarName: form.envVarName,
    });

    if (!validation.valid) {
      setErrors(validation.errors);
      return;
    }

    const existing = editingId ? agents.find((a) => a.id === editingId) : undefined;
    const saved: AgentProfile = {
      id: existing?.id ?? `agent-${Date.now()}`,
      name: form.name.trim(),
      shortTag: (form.shortTag.trim() || form.name.trim().split(' ')[0]).slice(0, 14),
      accountLabel: form.accountLabel.trim() || 'Default account',
      cursorColor: form.cursorColor || CURSOR_PALETTE[0],
      provider: form.provider,
      model: form.model.trim(),
      endpoint: form.endpoint.trim(),
      subscriptionLabel: form.subscriptionLabel.trim() || 'Custom plan',
      authMode: form.authMode,
      envVarName: form.authMode === 'env_token' ? form.envVarName.trim() : undefined,
      supportsVision: form.supportsVision,
      supportsDirectControl: form.supportsDirectControl,
      supportsVoice: form.supportsVoice,
      isDefault: existing?.isDefault ?? false,
      notes: form.notes.trim() || 'Custom desktop agent configured for PaneChorus.',
      permissions: { ...form.permissions },
      lastStatus: existing?.lastStatus ?? 'bridge_required',
      lastMessage: existing?.lastMessage,
      lastCheckedAt: existing?.lastCheckedAt,
    };

    onSaveAgent(saved);
    setModalOpen(false);
  };

  const handleProbe = async (agent: AgentProfile) => {
    if (shouldSkipProbe(agent, efficiency)) {
      onUpdateAgentStatus(
        agent.id,
        agent.lastStatus ?? 'ready',
        `Reused cached status (${efficiency.cacheTtlMinutes}m TTL — no re-probe needed).`,
        agent.lastCheckedAt,
      );
      return;
    }
    setTestingId(agent.id);
    try {
      const response = await fetch('/api/agent/probe', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ provider: agent.provider, endpoint: agent.endpoint }),
      });
      const data = await response.json();
      const nextStatus: AgentConnectionState =
        data.status === 'ready' ||
        data.status === 'bridge_required' ||
        data.status === 'unconfigured' ||
        data.status === 'offline'
          ? data.status
          : 'error';
      onUpdateAgentStatus(
        agent.id,
        nextStatus,
        String(data.message || 'Check finished.'),
        new Date().toISOString(),
      );
    } catch {
      onUpdateAgentStatus(agent.id, 'error', 'Unable to reach PaneChorus server to probe endpoint.');
    } finally {
      setTestingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
            Connected agents & subscriptions
          </h2>
          <p className="text-sm text-slate-600 dark:text-slate-300 mt-1">
            Switch between built-in Gemini, your existing ChatGPT/Claude/IDE subscriptions, or local Ollama models.
          </p>
        </div>
        <button
          type="button"
          onClick={openAdd}
          className="inline-flex h-10 items-center gap-1.5 px-4 rounded-md bg-[#0067C0] text-white text-xs font-semibold hover:bg-[#0055A0] transition-colors whitespace-nowrap shrink-0"
        >
          <Plus className="h-4 w-4" />
          Add Agent
        </button>
      </div>

      {/* Filter & Search Row */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div
          role="tablist"
          aria-label="Filter agents by type"
          className="inline-flex items-center p-0.5 rounded-md bg-slate-200/70 dark:bg-slate-800 self-start overflow-x-auto max-w-full"
        >
          {(
            [
              ['all', 'All'],
              ['subscription', 'Subscriptions'],
              ['local', 'Local'],
              ['builtin', 'Built-in'],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={category === id}
              onClick={() => setCategory(id)}
              className={`px-3 py-1.5 rounded text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                category === id
                  ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-sm'
                  : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <label className="relative flex items-center w-full sm:w-64">
          <Search className="h-4 w-4 text-slate-400 absolute left-3 pointer-events-none" />
          <input
            type="search"
            aria-label="Search agents"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter agents or models"
            className="w-full h-9 pl-9 pr-3 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus-visible:outline-2 focus-visible:outline-[#0067C0]"
          />
        </label>
      </div>

      {/* Flat Single-Elevation Table */}
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-x-auto">
        {visibleAgents.length === 0 ? (
          <div className="p-8 text-center">
            <p className="text-sm font-medium text-slate-900 dark:text-slate-100">
              No agents match your current filter.
            </p>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
              Clear the search query or add a new subscription or local model.
            </p>
          </div>
        ) : (
          <table className="w-full text-left border-collapse min-w-[740px]">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 text-xs font-medium text-slate-500 dark:text-slate-400">
                <th className="py-3 px-4">Agent & Model</th>
                <th className="py-3 px-4">Subscription / Auth</th>
                <th className="py-3 px-4">Capabilities</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-xs">
              {visibleAgents.map((agent) => {
                const st = statusLabel(agent.lastStatus);
                const caps = [
                  agent.supportsVision ? 'Vision' : null,
                  agent.supportsDirectControl ? 'Control' : null,
                  agent.supportsVoice ? 'Voice' : null,
                ]
                  .filter(Boolean)
                  .join(' · ');

                return (
                  <tr
                    key={agent.id}
                    className="hover:bg-slate-50/70 dark:hover:bg-slate-800/40 transition-colors align-top"
                  >
                    <td className="py-3.5 px-4">
                      <p className="font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                        <span
                          aria-hidden="true"
                          style={{ backgroundColor: agent.cursorColor }}
                          className="h-2.5 w-2.5 rounded-full shrink-0"
                        />
                        <span>{agent.name}</span>
                        {agent.isDefault && (
                          <span className="text-xs font-normal text-[#0067C0] dark:text-sky-300">
                            Default
                          </span>
                        )}
                      </p>
                      <p className="text-slate-500 dark:text-slate-400 font-mono text-[11px] mt-0.5 pl-4.5">
                        {agent.shortTag} · {agent.accountLabel} · {agent.model}
                      </p>
                      <p className="text-slate-500 dark:text-slate-400 text-[11px] mt-0.5 truncate max-w-xs pl-4.5">
                        {agent.endpoint}
                      </p>
                    </td>
                    <td className="py-3.5 px-4 text-slate-700 dark:text-slate-300">
                      <p className="font-medium">{agent.subscriptionLabel}</p>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                        {AUTH_MODE_LABELS[agent.authMode]}
                      </p>
                    </td>
                    <td className="py-3.5 px-4 text-slate-600 dark:text-slate-300 whitespace-nowrap">
                      {caps || 'Text only'}
                    </td>
                    <td className="py-3.5 px-4">
                      <p className={`font-medium ${st.tone}`}>{st.text}</p>
                      {agent.lastMessage && (
                        <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5 max-w-[200px]">
                          {agent.lastMessage}
                        </p>
                      )}
                    </td>
                    <td className="py-3.5 px-4 text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-1">
                        {!agent.isDefault && (
                          <button
                            type="button"
                            onClick={() => onSetDefault(agent.id)}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded border border-slate-200 dark:border-slate-700 text-[11px] font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800"
                          >
                            <Check className="h-3 w-3" /> Set default
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => handleProbe(agent)}
                          disabled={testingId === agent.id}
                          className="px-2.5 py-1.5 rounded border border-slate-200 dark:border-slate-700 text-[11px] font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-50"
                        >
                          {testingId === agent.id ? 'Testing...' : 'Test'}
                        </button>
                        <button
                          type="button"
                          aria-label={`Edit ${agent.name}`}
                          onClick={() => openEdit(agent)}
                          className="p-1.5 rounded text-slate-500 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-slate-800"
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Duplicate ${agent.name}`}
                          onClick={() => onDuplicateAgent(agent)}
                          className="p-1.5 rounded text-slate-500 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100 dark:hover:bg-slate-800"
                        >
                          <Copy className="h-3.5 w-3.5" />
                        </button>
                        {agents.length > 1 && (
                          pendingDeleteId === agent.id ? (
                            <button
                              type="button"
                              onClick={() => {
                                onDeleteAgent(agent.id);
                                setPendingDeleteId(null);
                              }}
                              className="px-2 py-1 rounded bg-rose-600 text-white text-[11px] font-medium"
                            >
                              Confirm
                            </button>
                          ) : (
                            <button
                              type="button"
                              aria-label={`Delete ${agent.name}`}
                              onClick={() => setPendingDeleteId(agent.id)}
                              className="p-1.5 rounded text-slate-500 hover:text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/40"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          )
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {/* Task Routing */}
      <section className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5">
        <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
          Automatic task routing
        </h3>
        <p className="text-xs text-slate-600 dark:text-slate-300 mt-1">
          Assign specialized agents so your fast visual model guides clicks while a coding subscription handles PowerShell scripts.
        </p>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mt-4">
          {[
            {
              label: 'Visual guide & screen reading',
              key: 'visionAgentId' as const,
            },
            {
              label: 'PowerShell & terminal actions',
              key: 'terminalAgentId' as const,
            },
            {
              label: 'Safety review before risky steps',
              key: 'safetyReviewAgentId' as const,
            },
          ].map((slot) => (
            <label key={slot.key} className="block space-y-1.5">
              <span className="text-xs font-medium text-slate-700 dark:text-slate-300">
                {slot.label}
              </span>
              <select
                value={routing[slot.key]}
                onChange={(e) =>
                  onUpdateRouting({
                    ...routing,
                    [slot.key]: e.target.value,
                  })
                }
                className="w-full h-9 rounded-md border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 pl-3 pr-8 text-xs text-slate-900 dark:text-slate-100"
              >
                {agents.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </select>
            </label>
          ))}
        </div>
      </section>

      {/* Add / Edit Agent Modal */}
      {modalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="agent-modal-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/50 p-4"
        >
          <form
            onSubmit={handleSubmit}
            className="w-full max-w-lg rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 shadow-2xl overflow-hidden"
          >
            <div className="flex items-center justify-between px-5 py-4 border-b border-slate-200 dark:border-slate-800">
              <h3
                id="agent-modal-title"
                className="text-sm font-semibold text-slate-900 dark:text-slate-100"
              >
                {editingId ? 'Edit agent' : 'Add custom agent or subscription'}
              </h3>
              <button
                type="button"
                aria-label="Close modal"
                onClick={() => setModalOpen(false)}
                className="p-1 rounded text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="p-5 space-y-4 max-h-[70vh] overflow-y-auto text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <label className="block space-y-1">
                  <span className="font-medium text-slate-700 dark:text-slate-300">Display name</span>
                  <input
                    type="text"
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    placeholder="e.g. Local Ollama Qwen"
                    className="w-full h-9 px-3 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
                  />
                  {errors.name && <p className="text-rose-600 text-[11px]">{errors.name}</p>}
                </label>

                <label className="block space-y-1">
                  <span className="font-medium text-slate-700 dark:text-slate-300">Provider type</span>
                  <select
                    value={form.provider}
                    onChange={(e) => setForm({ ...form, provider: e.target.value as AgentProvider })}
                    className="w-full h-9 px-3 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
                  >
                    {Object.entries(PROVIDER_LABELS)
                      .filter(([key]) => key !== 'gemini_builtin')
                      .map(([key, label]) => (
                        <option key={key} value={key}>
                          {label}
                        </option>
                      ))}
                  </select>
                </label>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <label className="block space-y-1">
                  <span className="font-medium text-slate-700 dark:text-slate-300">Model or CLI target</span>
                  <input
                    type="text"
                    value={form.model}
                    onChange={(e) => setForm({ ...form, model: e.target.value })}
                    placeholder="qwen2.5vl:7b"
                    className="w-full h-9 px-3 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 font-mono"
                  />
                  {errors.model && <p className="text-rose-600 text-[11px]">{errors.model}</p>}
                </label>

                <label className="block space-y-1">
                  <span className="font-medium text-slate-700 dark:text-slate-300">Subscription label</span>
                  <input
                    type="text"
                    value={form.subscriptionLabel}
                    onChange={(e) => setForm({ ...form, subscriptionLabel: e.target.value })}
                    placeholder="Pro / Max / Local GPU"
                    className="w-full h-9 px-3 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
                  />
                </label>
              </div>

              <label className="block space-y-1">
                <span className="font-medium text-slate-700 dark:text-slate-300">
                  Endpoint URL, CLI URI, or MCP bridge
                </span>
                <input
                  type="text"
                  value={form.endpoint}
                  onChange={(e) => setForm({ ...form, endpoint: e.target.value })}
                  placeholder="http://localhost:11434/v1 or cli://codex"
                  className="w-full h-9 px-3 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 font-mono"
                />
                {errors.endpoint && <p className="text-rose-600 text-[11px]">{errors.endpoint}</p>}
              </label>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <label className="block space-y-1">
                  <span className="font-medium text-slate-700 dark:text-slate-300">Auth mode</span>
                  <select
                    value={form.authMode}
                    onChange={(e) =>
                      setForm({ ...form, authMode: e.target.value as AgentAuthMode })
                    }
                    className="w-full h-9 px-3 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
                  >
                    {Object.entries(AUTH_MODE_LABELS)
                      .filter(([key]) => key !== 'server_managed')
                      .map(([key, label]) => (
                        <option key={key} value={key}>
                          {label}
                        </option>
                      ))}
                  </select>
                </label>

                {form.authMode === 'env_token' && (
                  <label className="block space-y-1">
                    <span className="font-medium text-slate-700 dark:text-slate-300">
                      Windows env var name
                    </span>
                    <input
                      type="text"
                      value={form.envVarName}
                      onChange={(e) => setForm({ ...form, envVarName: e.target.value })}
                      placeholder="MY_AGENT_TOKEN"
                      className="w-full h-9 px-3 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100 font-mono"
                    />
                    {errors.envVarName && (
                      <p className="text-rose-600 text-[11px]">{errors.envVarName}</p>
                    )}
                  </label>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <label className="block space-y-1">
                  <span className="font-medium text-slate-700 dark:text-slate-300">Cursor name tag</span>
                  <input
                    type="text"
                    value={form.shortTag}
                    onChange={(e) => setForm({ ...form, shortTag: e.target.value })}
                    placeholder="e.g. Ollama"
                    className="w-full h-9 px-3 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
                  />
                </label>

                <label className="block space-y-1">
                  <span className="font-medium text-slate-700 dark:text-slate-300">Account / seat label</span>
                  <input
                    type="text"
                    value={form.accountLabel}
                    onChange={(e) => setForm({ ...form, accountLabel: e.target.value })}
                    placeholder="Work Pro / Personal"
                    className="w-full h-9 px-3 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-slate-100"
                  />
                </label>
              </div>

              <div className="space-y-1.5">
                <span className="font-medium text-slate-700 dark:text-slate-300 block">
                  Virtual cursor color
                </span>
                <div className="flex items-center gap-2">
                  {CURSOR_PALETTE.map((hex) => (
                    <button
                      key={hex}
                      type="button"
                      aria-label={`Select cursor color ${hex}`}
                      onClick={() => setForm({ ...form, cursorColor: hex })}
                      style={{ backgroundColor: hex }}
                      className={`h-6 w-6 rounded-full transition-transform ${
                        form.cursorColor === hex ? 'ring-2 ring-offset-2 ring-[#0067C0] scale-110' : ''
                      }`}
                    />
                  ))}
                </div>
              </div>

              <fieldset className="space-y-2 pt-2 border-t border-slate-100 dark:border-slate-800">
                <legend className="font-medium text-slate-700 dark:text-slate-300">
                  Permissions on your shared Windows desktop
                </legend>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  {(
                    [
                      ['readScreen', 'Read screen / UI tree'],
                      ['virtualInput', 'Own virtual mouse & keyboard'],
                      ['proactiveSuggest', 'Propose proactive tasks'],
                      ['groupDiscuss', 'Speak in Group Chat'],
                      ['delegateTasks', 'Coordinate other agents'],
                      ['requireConfirmRisky', 'Ask before risky actions'],
                    ] as const
                  ).map(([key, label]) => (
                    <label
                      key={key}
                      className="inline-flex items-center gap-2 text-slate-700 dark:text-slate-300"
                    >
                      <input
                        type="checkbox"
                        checked={form.permissions[key]}
                        onChange={(e) =>
                          setForm({
                            ...form,
                            permissions: { ...form.permissions, [key]: e.target.checked },
                          })
                        }
                        className="accent-[#0067C0]"
                      />
                      {label}
                    </label>
                  ))}
                </div>
              </fieldset>
            </div>

            <div className="flex items-center justify-end gap-2 px-5 py-3 border-t border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/50">
              <button
                type="button"
                onClick={() => setModalOpen(false)}
                className="px-3.5 py-2 rounded-md border border-slate-300 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-4 py-2 rounded-md bg-[#0067C0] text-xs font-semibold text-white hover:bg-[#0055A0]"
              >
                Save agent
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
