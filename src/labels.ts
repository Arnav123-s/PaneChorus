import type {
  TaskStep,
  AgentPermissions,
  AgentProfile,
  AgentProvider,
  AgentStatus,
  AgentTask,
  DesktopMode,
  Rank,
  RiskCategory,
  SessionRecord,
  TaskSource,
  TaskStatus,
} from './types';

export const CURSOR_PALETTE = ['#B4532A', '#2F7F73', '#7256A8', '#3B6EA5', '#A8324E', '#93468F', '#5A5048'];

/** The first of the choices that is taken least. */
export function rarest<T>(choices: readonly T[], taken: readonly T[]): T {
  const often = choices.map((choice) => taken.filter((t) => t === choice).length);
  return choices[often.indexOf(Math.min(...often))];
}

const letters = (text: string) => text.toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
/** The name on the cursor goes along with the name, unless it is one of its own, such as "CW" for "Claude for work". */
export const tagFollows = (name: string, tag: string) => letters(name).includes(letters(tag));
export const tagOf = (name: string) => name.trim().slice(0, 14).trim();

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
  openai_compatible: 'Local or other service',
  gemini: 'Google Gemini',
  anthropic: 'Anthropic Claude',
  codex_cli: 'Codex CLI',
  claude_cli: 'Claude Code CLI',
  gemini_cli: 'Gemini CLI',
  copilot_cli: 'GitHub Copilot CLI',
  opencode_cli: 'OpenCode',
  hermes_cli: 'Hermes Agent',
};

/** Who thinks for this agent, and what pays for it: "claude-opus-5-6 · Claude Max plan". */
export function originOf(agent: Pick<AgentProfile, 'provider' | 'model' | 'lastModel' | 'paidBy'>): string {
  const model = (agent.lastModel || (agent.model === 'default' ? '' : agent.model)).split('/').at(-1)!.replace(/\[.*\]$|:latest$|-\d{8}$/, '');
  return [model, agent.paidBy || PROVIDER_LABELS[agent.provider]].filter(Boolean).join(' · ');
}

export const MODE_LABELS: Record<DesktopMode, string> = {
  co_work: 'Side by side',
  guide: 'Show me how',
  control: 'Use my mouse',
};

export const RANK_LABELS: Record<Rank, string> = { head: 'Head agent', manager: 'Manager', submanager: 'Sub-manager', helper: 'Helper' };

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
  schedule: 'Scheduled',
};

const GREEN = 'text-emerald-700 dark:text-emerald-400';
const AMBER = 'text-amber-700 dark:text-amber-400';
const RED = 'text-rose-700 dark:text-rose-400';
const GRAY = 'text-slate-600 dark:text-slate-300';
const BLUE = 'text-brand dark:text-brand-soft';

export const TASK_STATUS: Record<TaskStatus, { label: string; tone: string }> = {
  thinking: { label: 'Thinking', tone: BLUE },
  acting: { label: 'Working', tone: BLUE },
  awaiting_approval: { label: 'Needs your OK', tone: AMBER },
  paused: { label: 'Paused', tone: AMBER },
  waiting: { label: 'Talking with a teammate', tone: AMBER },
  completed: { label: 'Done', tone: GREEN },
  failed: { label: 'Did not work', tone: RED },
  denied: { label: 'You said no', tone: AMBER },
  stopped: { label: 'Stopped', tone: GRAY },
};

export const AGENT_STATUS: Record<AgentStatus, { label: string; tone: string }> = {
  ready: { label: 'Ready', tone: GREEN },
  unconfigured: { label: 'Needs setup', tone: AMBER },
  offline: { label: 'Not running', tone: RED },
  error: { label: 'Problem', tone: RED },
  unknown: { label: 'Not checked yet', tone: GRAY },
};

export const isActive = (task: AgentTask) =>
  ['thinking', 'acting', 'awaiting_approval', 'paused', 'waiting'].includes(task.status);

/** The name used for @mentions. Must match handle_of() in the service. */
export const handleOf = (agent: Pick<AgentProfile, 'shortTag'>) =>
  agent.shortTag.toLowerCase().replace(/[^a-z0-9]+/g, '');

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

/** "9:05 AM" today, "Yesterday, 9:05 AM", and before that with the date. */
export function formatTime(iso: string, now = new Date()): string {
  const then = new Date(iso);
  const time = then.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  const day = (date: Date) => new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
  const ago = Math.round((day(now) - day(then)) / 86_400_000);
  if (ago === 0) return time;
  if (ago === 1) return `Yesterday, ${time}`;
  return `${then.toLocaleDateString([], { month: 'short', day: 'numeric', ...(then.getFullYear() !== now.getFullYear() && { year: 'numeric' }) })}, ${time}`;
}

/** "8 s", "1 min 5 s", "2 h 3 min" */
export function lasted(seconds: number): string {
  const whole = Math.round(seconds);
  if (whole < 60) return `${whole} s`;
  if (whole < 3600) return `${Math.floor(whole / 60)} min${whole % 60 ? ` ${whole % 60} s` : ''}`;
  const minutes = Math.round(whole / 60);
  return `${Math.floor(minutes / 60)} h${minutes % 60 ? ` ${minutes % 60} min` : ''}`;
}

export type Mood = 'idle' | 'thinking' | 'working' | 'asking' | 'talking' | 'sleeping' | 'happy' | 'sad' | 'away';

export const moodSays: Record<Mood, string> = {
  idle: 'resting', thinking: 'thinking', working: 'working', asking: 'asking you something', talking: 'talking with a teammate',
  sleeping: 'paused', happy: 'done', sad: 'it did not work', away: 'not connected',
};

/** How the pet of an agent looks, from what the agent really does. */
export function moodOf(task: Pick<AgentTask, 'status'> | undefined, agent?: Pick<AgentProfile, 'paused' | 'lastStatus'>): Mood {
  if (task) {
    const moods: Record<TaskStatus, Mood> = {
      thinking: 'thinking', acting: 'working', awaiting_approval: 'asking', paused: 'sleeping', waiting: 'talking',
      completed: 'happy', failed: 'sad', denied: 'idle', stopped: 'idle',
    };
    return moods[task.status];
  }
  if (agent?.paused) return 'sleeping';
  return agent && agent.lastStatus !== 'ready' ? 'away' : 'idle';
}

/** A step in everyday words. The exact title stays under "Details". */
export function plainStep(step: Pick<TaskStep, 'title'>): string {
  return step.title
    .replace(/^Write \d+ characters? into .*$/, 'Write the text')
    .replace(/^Switch to window w?\d*$/, 'Go to the right window')
    .replace(/^Click (?:[a-z]+ )?"(.+)"$/i, 'Click “$1”')
    .replace(/^Open ([a-z])/, (_all, first: string) => `Open ${first.toUpperCase()}`)
    .replace(/^Run (?:a command|PowerShell): .*$/, 'Run a command');
}

/** What to tell the user at the end. The service repeats the last step when the agent did not write an answer of its own. */
export function plainSummary(task: Pick<AgentTask, 'status' | 'summary' | 'steps'>): string {
  const last = task.steps[task.steps.length - 1];
  if (task.status !== 'completed' || !last || task.summary !== `${last.title}: ${last.result}`) return task.summary;
  return ['run_command', 'look_up', 'read_page', 'read_file', 'list_folder'].includes(last.action) && last.result.trim() ? last.result : 'All done!';
}

export function doingNow(task: Pick<AgentTask, 'status' | 'steps' | 'pausedBy' | 'window' | 'asking'>): string {
  const last = task.steps[task.steps.length - 1];
  switch (task.status) {
    case 'thinking': return last ? 'Thinking about the next step…' : 'Reading your task…';
    case 'acting': return last ? `${plainStep(last)}…` : 'Working…';
    case 'awaiting_approval': return 'Has a question for you';
    case 'waiting': return task.asking ? 'Asking a higher-ranked teammate for the OK…' : 'Finding a solution with a teammate…';
    case 'paused': return task.pausedBy === 'mouse' ? 'Paused, because you moved the mouse' : 'Taking a nap until you wake it';
    default: return TASK_STATUS[task.status].label;
  }
}

/** Shared goals that are still being worked on, each with all its parts. */
export function teamsOf(tasks: AgentTask[]): { id: string; goal: string; parts: AgentTask[] }[] {
  const ids = [...new Set(tasks.filter((t) => t.team && isActive(t)).map((t) => t.team))];
  return ids.map((id) => {
    const parts = tasks.filter((t) => t.team === id);
    return { id, goal: parts[0].goal, parts };
  });
}
