export type NavSection = 'studio' | 'chat' | 'agents' | 'bridge' | 'history' | 'safety';

export type DesktopMode = 'co_work' | 'guide' | 'control';

export type DesktopWindowId = 'explorer' | 'powershell' | 'settings' | 'browser' | 'desktop';

export type RiskCategory =
  | 'none'
  | 'file_delete'
  | 'admin_shell'
  | 'external_message'
  | 'system_config';

export type AgentActionType =
  | 'click'
  | 'double_click'
  | 'type'
  | 'shortcut'
  | 'command'
  | 'inspect';

export type AgentProvider =
  | 'gemini_builtin'
  | 'openai_sub'
  | 'anthropic_sub'
  | 'local_ollama'
  | 'ide_bridge'
  | 'custom_mcp';

export type AgentAuthMode = 'server_managed' | 'local_cli_session' | 'oauth_browser' | 'env_token' | 'none';

export type AgentConnectionState = 'ready' | 'bridge_required' | 'unconfigured' | 'offline' | 'error' | 'unknown';

export interface AgentPermissions {
  readScreen: boolean;
  virtualInput: boolean;
  proactiveSuggest: boolean;
  groupDiscuss: boolean;
  delegateTasks: boolean;
  requireConfirmRisky: boolean;
}

export interface AgentProfile {
  id: string;
  name: string;
  shortTag: string;
  cursorColor: string;
  accountLabel: string;
  provider: AgentProvider;
  model: string;
  endpoint: string;
  subscriptionLabel: string;
  authMode: AgentAuthMode;
  envVarName?: string;
  supportsVision: boolean;
  supportsDirectControl: boolean;
  supportsVoice: boolean;
  isDefault: boolean;
  notes: string;
  permissions: AgentPermissions;
  lastStatus?: AgentConnectionState;
  lastMessage?: string;
  lastCheckedAt?: string;
}

export interface AgentWorkerCursor {
  agentId: string;
  agentName: string;
  shortTag: string;
  accountLabel: string;
  color: string;
  taskTitle: string;
  targetApp: DesktopWindowId;
  x: number;
  y: number;
  activeKeyPreview?: string;
  status: 'working' | 'typing' | 'awaiting_approval' | 'idle' | 'completed';
  stepIndex: number;
  totalSteps: number;
  steps: AgentStep[];
  startedAtMs: number;
}

export interface ProactiveSuggestion {
  id: string;
  agentId: string;
  title: string;
  reason: string;
  targetApp: DesktopWindowId;
  riskCategory: RiskCategory;
  steps: Omit<AgentStep, 'id' | 'status'>[];
  dismissed?: boolean;
}

export interface GroupChatMessage {
  id: string;
  senderId: string;
  senderName: string;
  senderType: 'user' | 'agent' | 'system';
  color?: string;
  subscriptionLabel?: string;
  replyTo?: string;
  text: string;
  timestamp: string;
  proposedAction?: {
    title: string;
    targetApp: DesktopWindowId;
    riskCategory: RiskCategory;
    agentId: string;
    dispatched?: boolean;
  };
}

export type SnapshotMode = 'ui_delta' | 'active_window' | 'dxgi_game' | 'full_frame';

export type InputTransport = 'uia_postmessage' | 'sendinput_scancode' | 'auto_adaptive';

export interface EfficiencySettings {
  snapshotMode: SnapshotMode;
  inputTransport: InputTransport;
  targetFps: 15 | 60 | 120 | 240;
  adaptiveOptimization: boolean;
  contextWindow: 'compact' | 'balanced';
  maxGroupAutoTurns: number;
  allowAgentCrossTalk: boolean;
  skipRepeatProbes: boolean;
  cacheTtlMinutes: 15 | 60 | 240;
  keepSessionsWarm: boolean;
}

export interface AgentStep {
  id: string;
  title: string;
  instruction: string;
  targetApp: DesktopWindowId;
  actionType: AgentActionType;
  x: number;
  y: number;
  typedText?: string;
  shortcut?: string;
  riskCategory: RiskCategory;
  resultNote: string;
  status: 'pending' | 'active' | 'awaiting_approval' | 'completed' | 'denied' | 'skipped';
}

export interface StarterWorkflow {
  id: string;
  title: string;
  description: string;
  targetApp: DesktopWindowId;
  summary: string;
  steps: Omit<AgentStep, 'id' | 'status'>[];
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

export interface RoutingConfig {
  visionAgentId: string;
  terminalAgentId: string;
  safetyReviewAgentId: string;
}

export type SessionStatus = 'completed' | 'paused' | 'denied' | 'stopped';

export interface SessionRecord {
  id: string;
  command: string;
  agentName: string;
  providerLabel: string;
  mode: DesktopMode;
  source: 'live_ai' | 'walkthrough' | 'proactive' | 'group_chat';
  status: SessionStatus;
  startedAt: string;
  durationSec: number;
  overridesCount: number;
  approvalsCount: number;
  steps: AgentStep[];
}

export interface DesktopFileItem {
  id: string;
  name: string;
  kind: 'folder' | 'pdf' | 'xlsx' | 'zip' | 'installer' | 'image';
  size: string;
  modified: string;
  folder?: string;
}

export interface TerminalLine {
  id: string;
  text: string;
  kind: 'prompt' | 'output' | 'success' | 'warning';
}
