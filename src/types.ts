/** Shapes sent by the desktop service (backend/panechorus). Everything shown in the UI comes from there. */

export type NavSection = 'studio' | 'chat' | 'agents' | 'schedule' | 'system' | 'history' | 'safety';
export type DesktopMode = 'co_work' | 'guide' | 'control';
export type RiskCategory = 'none' | 'file_delete' | 'admin_shell' | 'external_message' | 'system_config';
export type AgentProvider = 'gemini' | 'anthropic' | 'openai_compatible' | 'codex_cli' | 'claude_cli' | 'gemini_cli' | 'copilot_cli' | 'opencode_cli' | 'hermes_cli';
export type AgentStatus = 'ready' | 'unconfigured' | 'offline' | 'error' | 'unknown';
export type TaskStatus =
  | 'thinking'
  | 'acting'
  | 'awaiting_approval'
  | 'paused'
  | 'waiting'
  | 'completed'
  | 'failed'
  | 'denied'
  | 'stopped';

export interface AgentPermissions {
  readScreen: boolean;
  virtualInput: boolean;
  proactiveSuggest: boolean;
  groupDiscuss: boolean;
  delegateTasks: boolean;
  requireConfirmRisky: boolean;
  messageAgents: boolean;
}

export type Rank = 'head' | 'manager' | 'submanager' | 'helper';

export interface AgentProfile {
  id: string;
  name: string;
  shortTag: string;
  cursorColor: string;
  accountLabel: string;
  provider: AgentProvider;
  model: string;
  endpoint: string;
  envVarName: string;
  supportsVision: boolean;
  isDefault: boolean;
  paused?: boolean;
  showPointer?: boolean;
  notes: string;
  /** Missing on agents from before there were pets. */
  pet?: string;
  /** How it appears on the screen while it works, see cursors.py. */
  cursor?: string;
  /** Where its windows are: with yours, on a desktop of its own, or on one that agents share. */
  desktop?: 'mine' | 'own' | 'team';
  /** Given out by the user. Missing means helper. */
  rank?: Rank;
  /** For when it works on several things at once: a name for each. */
  nicknames?: string[];
  namedBy?: 'you' | 'itself';
  /** The model that really answered last, and which plan, key or computer it uses. */
  lastModel?: string;
  paidBy?: string;
  permissions: AgentPermissions;
  /** False for a suggestion of the setup that the user never connected. */
  added?: boolean;
  lastStatus: AgentStatus;
  lastMessage: string;
  lastCheckedAt: string | null;
}

export interface TaskStep {
  id: string;
  title: string;
  detail: string;
  action: string;
  app: string;
  riskCategory: RiskCategory;
  status: 'active' | 'awaiting_approval' | 'completed' | 'failed' | 'denied' | 'stopped';
  /** The agent that answered in place of the user. */
  answeredBy?: string;
  result: string;
}

export interface AgentTask {
  id: string;
  agentId: string;
  agentName: string;
  shortTag: string;
  color: string;
  task: string;
  mode: DesktopMode;
  source: TaskSource;
  status: TaskStatus;
  pausedBy: 'you' | 'mouse';
  steps: TaskStep[];
  summary: string;
  tokens: number;
  startedAt: string;
  window: string;
  /** The same for all parts of one shared goal, else empty. */
  team: string;
  goal: string;
  /** The agents it works together with right now. */
  partners: string[];
  /** The agent it asks for permission right now, else empty. */
  asking: string;
  /** The parts of a longer task, in order. Empty when there is only one. */
  plan: { text: string; done: boolean }[];
  /** The file name of the last picture that it drew, else empty. */
  picture: string;
  /** How many changes to files and the wallpaper can be taken back. */
  changes: number;
}

export type TaskSource = 'command' | 'team' | 'proactive' | 'group_chat' | 'other_app' | 'schedule';

export interface Approval {
  id: string;
  taskId: string;
  agentId: string;
  agentName: string;
  color: string;
  kind: 'risk' | 'guide' | 'borrow';
  title: string;
  detail: string;
  exact: string;
  window: string;
  riskCategory: RiskCategory;
  reason: string;
  canRemember: boolean;
  review: { agentName: string; verdict: string; opinion: string } | null;
}

export interface Suggestion {
  id: string;
  agentId: string;
  task: string;
  reason: string;
}

export interface Chat {
  id: string;
  name: string;
  /** Empty means every agent. */
  members: string[];
}

export interface ChatMessage {
  id: string;
  /** Missing on messages from before there were several chats. */
  chatId?: string;
  /** Set when one agent wrote to another while working. */
  to?: string;
  automatic?: boolean;
  senderId: string;
  senderName: string;
  senderType: 'user' | 'agent' | 'system';
  color?: string;
  model?: string;
  replyTo?: string;
  text: string;
  timestamp: string;
  tokens?: number;
  proposal?: { task: string; launched: boolean; agentId?: string };
}

export interface SafetyPolicy {
  confirmFileDelete: boolean;
  confirmAdminShell: boolean;
  confirmExternalMessage: boolean;
  confirmSystemConfig: boolean;
  overrideSensitivity: 'low' | 'medium' | 'high';
  defaultMode: DesktopMode;
  voiceAutoSend: boolean;
}

export interface UpdateState {
  /** False when it runs from its source. */
  possible: boolean;
  /** Empty while there is no newer one. */
  version: string;
  news: string;
  page: string;
  /** Whether it can install the new version itself. */
  itself: boolean;
  /** Of the download, 100 while it is being installed. */
  percent: number | null;
  looked: boolean;
  error: string;
}

export interface StudioSettings {
  /** Once a day. */
  lookForUpdates: boolean;
  snapshotMode: 'ui_tree' | 'active_window' | 'full_frame';
  contextWindow: 'compact' | 'balanced';
  maxGroupAutoTurns: number;
  allowAgentCrossTalk: boolean;
  maxStepsPerTask: number;
  maxTokensPerTask: number;
  allowOtherApps: boolean;
  maxAgentsAtOnce: number;
  showPointers: boolean;
  /** Open apps and write in a way that you can follow. */
  byHand: boolean;
  /** The model next to the name on the pointer. */
  showModels: boolean;
  /** Which steps an agent of each rank may allow for agents below it. */
  rankPowers: Record<Exclude<Rank, 'helper'>, Exclude<RiskCategory, 'none'>[]>;
  notify: 'all' | 'questions' | 'off';
  askStyle: 'card' | 'pet' | 'pointer' | 'hidden';
  /** Off: nothing listens and nobody talks, until it is switched on again. */
  voice: boolean;
  /** Who turns speech into text: 'app' (this computer), 'browser', or the id of an agent whose service does it. */
  voiceHears: string;
  /** 'computer' or the id of an agent whose service does it. */
  voiceSpeaks: string;
  voiceOnlyMe: boolean;
}

export type VoicePart = 'english' | 'languages' | 'owner';

export interface VoiceState {
  /** False where the voice program does not exist for this kind of computer. */
  possible: boolean;
  parts: VoicePart[];
  /** To download, in MB. */
  sizes: Record<VoicePart, number>;
  progress: { part: VoicePart; percent: number; error: string } | null;
  knowsOwner: boolean;
  services: { id: string; hears: boolean; speaks: boolean }[];
}

export interface RoutingConfig {
  visionAgentId: string;
  terminalAgentId: string;
  safetyReviewAgentId: string;
}

export interface SessionRecord {
  id: string;
  command: string;
  agentName: string;
  provider: AgentProvider;
  model: string;
  /** Missing on tasks from before it was noted. */
  paidBy?: string;
  mode: DesktopMode;
  source: TaskSource;
  status: TaskStatus;
  summary: string;
  startedAt: string;
  durationSec: number;
  approvalsCount: number;
  overridesCount: number;
  tokens: number;
  steps: TaskStep[];
}

/** A task for later, or one that comes back. Times are on the clock of this computer. */
export interface ScheduledTask {
  id: string;
  task: string;
  /** 'auto', the id of an agent, or empty when that agent was removed. */
  agentId: string;
  repeat: 'once' | 'days' | 'hours';
  time?: string;
  date?: string;
  /** 0 is Monday. */
  days?: number[];
  hours?: number;
  /** Do it later if PaneChorus was closed at that time. */
  catchUp: boolean;
  on: boolean;
  /** Empty when there is no next time. */
  next: string;
  last: { at: string; status: TaskStatus | 'missed'; summary: string; taskId?: string } | null;
  /** The task that works on it right now, else empty. */
  taskId: string;
  /** Why it could not start yet, else empty. */
  waiting: string;
}

export interface StudioState {
  schedule: ScheduledTask[];
  /** Agents that the setup can wake up, and that the user never connected. Split off from the agents in App.tsx. */
  starters?: AgentProfile[];
  version: string;
  update: UpdateState;
  mcpCommand: string[];
  desktopAvailable: boolean;
  /** What does not work on this computer, or empty. */
  desktopNote: string;
  voice: VoiceState;
  /** A local model that is on its way. */
  download: { model: string; percent: number; error: string } | null;
  /** Desktops that agents have for themselves. Null where the system has none. */
  rooms: { open: { key: string; name: string }[]; visiting: string } | null;
  system: 'windows' | 'linux' | 'mac';
  agents: AgentProfile[];
  policy: SafetyPolicy;
  settings: StudioSettings;
  routing: RoutingConfig;
  chats: Chat[];
  messages: ChatMessage[];
  sessions: SessionRecord[];
  tasks: AgentTask[];
  approvals: Approval[];
  suggestions: Suggestion[];
  /** Chat id to the agents that are answering in it. */
  chatBusy: Record<string, string[]>;
}

export interface SettingsPatch {
  policy?: Partial<SafetyPolicy>;
  settings?: Partial<StudioSettings>;
  routing?: Partial<RoutingConfig>;
}
