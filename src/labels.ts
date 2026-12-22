import type {
  AgentPermissions,
  AgentProfile,
  AgentProvider,
  AgentStatus,
  AgentTask,
  DesktopMode,
  RiskCategory,
  SessionRecord,
  TaskSource,
  TaskStatus,
} from './types';

export const CURSOR_PALETTE = ['#0067C0', '#0F766E', '#B45309', '#4F46E5', '#BE123C', '#334155'];

export const DEFAULT_PERMISSIONS: AgentPermissions = {
  readScreen: true,
  virtualInput: true,
  proactiveSuggest: true,
  groupDiscuss: true,
  delegateTasks: false,
  requireConfirmRisky: true,
  messageAgents: true,
};

export const PROVIDER_LABELS: Record<AgentProvider, string> = {
  openai_compatible: 'Local or OpenAI-compatible',
  gemini: 'Google Gemini',
  anthropic: 'Anthropic Claude',
  codex_cli: 'Codex CLI',
  claude_cli: 'Claude Code CLI',
  gemini_cli: 'Gemini CLI',
  copilot_cli: 'GitHub Copilot CLI',
};

export const MODE_LABELS: Record<DesktopMode, string> = {
  co_work: 'Co-Work',
  guide: 'Guide',
  control: 'Control',
};

export const RISK_LABELS: Record<RiskCategory, string> = {
  none: 'Low risk',
  file_delete: 'Deletes or replaces content',
  admin_shell: 'Runs a command',
  external_message: 'Sends something out',
  system_config: 'Changes the system',
};

export const SOURCE_LABELS: Record<TaskSource, string> = {
  command: 'Your command',
  team: 'Team task',
  proactive: 'Suggestion',
  group_chat: 'Group chat',
  other_app: 'Another AI app',
};

const GREEN = 'text-emerald-700 dark:text-emerald-400';
const AMBER = 'text-amber-700 dark:text-amber-400';
const RED = 'text-rose-700 dark:text-rose-400';
const GRAY = 'text-slate-600 dark:text-slate-300';
const BLUE = 'text-[#0067C0] dark:text-sky-300';

export const TASK_STATUS: Record<TaskStatus, { label: string; tone: string }> = {
  thinking: { label: 'Thinking', tone: BLUE },
  acting: { label: 'Working', tone: BLUE },
  awaiting_approval: { label: 'Waiting for you', tone: AMBER },
  paused: { label: 'Paused', tone: AMBER },
  waiting: { label: 'Waiting for another agent', tone: AMBER },
  completed: { label: 'Completed', tone: GREEN },
  failed: { label: 'Failed', tone: RED },
  denied: { label: 'Denied', tone: AMBER },
  stopped: { label: 'Stopped', tone: GRAY },
};

export const AGENT_STATUS: Record<AgentStatus, { label: string; tone: string }> = {
  ready: { label: 'Ready', tone: GREEN },
  unconfigured: { label: 'Needs setup', tone: AMBER },
  offline: { label: 'Not running', tone: RED },
  error: { label: 'Problem', tone: RED },
  unknown: { label: 'Not tested', tone: GRAY },
};

export const isActive = (task: AgentTask) =>
  ['thinking', 'acting', 'awaiting_approval', 'paused', 'waiting'].includes(task.status);

/** The name used for @mentions. Must match handle_of() in the service. */
export const handleOf = (agent: Pick<AgentProfile, 'shortTag'>) =>
  agent.shortTag.toLowerCase().replace(/[^a-z0-9]+/g, '');

export const initials = (tag: string) => (tag.replace(/[^A-Za-z0-9]/g, '').slice(0, 2) || '?').toUpperCase();

/** Handles that match the @mention being typed at the end of the text. */
export function mentionMatches(text: string, agents: AgentProfile[]): AgentProfile[] {
  const typed = /(?:^|\s)@([a-z0-9]*)$/i.exec(text);
  return typed ? agents.filter((a) => handleOf(a).startsWith(typed[1].toLowerCase())) : [];
}

export const completeMention = (text: string, agent: AgentProfile) =>
  text.replace(/@[a-z0-9]*$/i, `@${handleOf(agent)} `);

export function filterAgents(agents: AgentProfile[], kind: 'all' | 'key' | 'cli', query: string): AgentProfile[] {
  const words = query.trim().toLowerCase();
  return agents.filter((agent) => {
    const cli = agent.provider.endsWith('_cli');
    if (kind !== 'all' && (kind === 'cli') !== cli) return false;
    return !words || `${agent.name} ${agent.shortTag} ${agent.model} ${agent.notes}`.toLowerCase().includes(words);
  });
}

export function filterSessions(sessions: SessionRecord[], status: 'all' | TaskStatus, query: string): SessionRecord[] {
  const words = query.trim().toLowerCase();
  return sessions.filter(
    (s) => (status === 'all' || s.status === status) && (!words || `${s.command} ${s.agentName}`.toLowerCase().includes(words)),
  );
}

export const formatTime = (iso: string) =>
  new Date(iso).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
