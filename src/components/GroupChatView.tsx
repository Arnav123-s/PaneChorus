import {
  AlertCircle,
  ArrowUp,
  AtSign,
  Check,
  CornerUpLeft,
  Folder,
  Globe,
  Monitor,
  Play,
  RotateCcw,
  Settings,
  ShieldAlert,
  SlidersHorizontal,
  Terminal,
  Trash2,
  X,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import type {
  AgentProfile,
  DesktopWindowId,
  EfficiencySettings,
  GroupChatMessage,
  RiskCategory,
} from '../types';
import {
  describeCaptureProfile,
  estimateTokenSavingsPercent,
  getRiskLabel,
} from '../utils/agentLogic';

interface GroupChatViewProps {
  agents: AgentProfile[];
  messages: GroupChatMessage[];
  efficiency: EfficiencySettings;
  onUpdateEfficiency: (next: EfficiencySettings) => void;
  onToggleAgentChatPermission: (agentId: string) => void;
  onSendMessage: (text: string, participantIds: string[]) => Promise<void>;
  onDispatchAction: (
    messageId: string,
    action: {
      agentId: string;
      title: string;
      targetApp: DesktopWindowId;
      riskCategory: RiskCategory;
    },
  ) => void;
  onClearMessages?: () => void;
  onResetMessages?: () => void;
  sending: boolean;
  errorMessage: string | null;
  onDismissError: () => void;
  tokensSavedNote: string | null;
}

const QUICK_PROMPTS = [
  'Split Explorer cleanup and PowerShell temp scan across @Gemini and @Codex',
  'Review our Q4 draft email attachments safely before sending',
  'Check Windows Update and compare fastest capture settings',
];

function getInitials(label: string): string {
  const clean = label.replace(/[^a-zA-Z0-9 ]/g, '').trim();
  const parts = clean.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return (clean.slice(0, 2) || 'AI').toUpperCase();
}

function getHandle(shortTag: string): string {
  return shortTag.toLowerCase().replace(/[^a-z0-9]+/g, '');
}

function formatMessageTime(iso: string): string {
  const parsed = new Date(iso);
  if (!Number.isFinite(parsed.getTime())) return '';
  return parsed.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function AppIcon({ app }: { app: DesktopWindowId }) {
  switch (app) {
    case 'powershell':
      return <Terminal className="h-3.5 w-3.5 text-sky-600 dark:text-sky-400 shrink-0" />;
    case 'browser':
      return <Globe className="h-3.5 w-3.5 text-indigo-600 dark:text-indigo-400 shrink-0" />;
    case 'settings':
      return <Settings className="h-3.5 w-3.5 text-slate-600 dark:text-slate-300 shrink-0" />;
    case 'explorer':
      return <Folder className="h-3.5 w-3.5 text-amber-600 dark:text-amber-400 shrink-0" />;
    default:
      return <Monitor className="h-3.5 w-3.5 text-[#0067C0] dark:text-sky-400 shrink-0" />;
  }
}

function renderMessageText(text: string, isUser: boolean) {
  const parts = text.split(/(@[a-zA-Z0-9_-]+)/g);
  return parts.map((part, idx) => {
    if (part.startsWith('@') && part.length > 1) {
      return (
        <span
          key={idx}
          className={
            isUser
              ? 'font-semibold underline decoration-white/50 underline-offset-2'
              : 'font-semibold text-[#0067C0] dark:text-sky-300'
          }
        >
          {part}
        </span>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

export function GroupChatView({
  agents,
  messages,
  efficiency,
  onUpdateEfficiency,
  onToggleAgentChatPermission,
  onSendMessage,
  onDispatchAction,
  onClearMessages,
  onResetMessages,
  sending,
  errorMessage,
  onDismissError,
  tokensSavedNote,
}: GroupChatViewProps) {
  const [draft, setDraft] = useState('');
  const [replyTarget, setReplyTarget] = useState<GroupChatMessage | null>(null);
  const [mobilePanelOpen, setMobilePanelOpen] = useState(false);
  const [mentionQuery, setMentionQuery] = useState<string | null>(null);
  const [mentionIndex, setMentionIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  const enabledAgents = useMemo(
    () => agents.filter((a) => a.permissions.groupDiscuss),
    [agents],
  );
  const savingsPct = estimateTokenSavingsPercent(
    efficiency.snapshotMode,
    efficiency.contextWindow,
  );
  const captureLabel = describeCaptureProfile(efficiency);

  const mentionMatches = useMemo(() => {
    if (mentionQuery === null) return [];
    const q = mentionQuery.toLowerCase();
    if (!q) return enabledAgents;
    return enabledAgents.filter((a) => {
      const handle = getHandle(a.shortTag);
      const nameWords = a.name.toLowerCase().split(/\s+/);
      return (
        handle.startsWith(q) ||
        a.shortTag.toLowerCase().startsWith(q) ||
        nameWords.some((w) => w.startsWith(q))
      );
    });
  }, [mentionQuery, enabledAgents]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages.length, sending]);

  const handleDraftChange = (val: string) => {
    setDraft(val);
    const match = val.match(/(?:^|\s)@([a-zA-Z0-9_-]*)$/);
    if (match) {
      setMentionQuery(match[1]);
      setMentionIndex(0);
    } else {
      setMentionQuery(null);
    }
  };

  const insertMention = (agent: AgentProfile, replaceActive = false) => {
    const handle = `@${getHandle(agent.shortTag)}`;
    setDraft((prev) => {
      if (replaceActive) {
        return prev.replace(/(?:^|\s)@[a-zA-Z0-9_-]*$/, (m) => {
          const lead = m.startsWith(' ') ? ' ' : '';
          return `${lead}${handle} `;
        });
      }
      const needsSpace = prev.length > 0 && !prev.endsWith(' ');
      return `${prev}${needsSpace ? ' ' : ''}${handle} `;
    });
    setMentionQuery(null);
    inputRef.current?.focus();
  };

  const handleReplyTo = (msg: GroupChatMessage) => {
    setReplyTarget(msg);
    const matchedAgent = agents.find((a) => a.id === msg.senderId);
    if (matchedAgent && matchedAgent.permissions.groupDiscuss) {
      const handle = `@${getHandle(matchedAgent.shortTag)}`;
      if (!draft.toLowerCase().includes(handle.toLowerCase())) {
        setDraft((prev) => `${handle} ${prev}`.trimStart());
      }
    }
    inputRef.current?.focus();
  };

  const submitText = async (raw: string) => {
    const trimmed = raw.trim();
    if (!trimmed || enabledAgents.length === 0 || sending) return;
    const outbound = replyTarget
      ? `[Replying to ${replyTarget.senderName}] ${trimmed}`
      : trimmed;
    setDraft('');
    setReplyTarget(null);
    setMentionQuery(null);
    await onSendMessage(
      outbound,
      enabledAgents.map((a) => a.id),
    );
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await submitText(draft);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (mentionMatches.length > 0 && mentionQuery !== null) {
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        setMentionIndex((i) => (i + 1) % mentionMatches.length);
        return;
      }
      if (e.key === 'ArrowUp') {
        e.preventDefault();
        setMentionIndex((i) => (i - 1 + mentionMatches.length) % mentionMatches.length);
        return;
      }
      if (e.key === 'Tab' || e.key === 'Enter') {
        e.preventDefault();
        insertMention(mentionMatches[mentionIndex] ?? mentionMatches[0], true);
        return;
      }
      if (e.key === 'Escape') {
        setMentionQuery(null);
      }
    }
  };

  const railContent = (
    <div className="space-y-4">
      <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden">
        <div className="px-4 py-3.5 border-b border-slate-100 dark:border-slate-800 flex items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
              Room members
            </h3>
            <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5 tabular-nums">
              {enabledAgents.length} of {agents.length} permitted to speak
            </p>
          </div>
          {mobilePanelOpen && (
            <button
              type="button"
              onClick={() => setMobilePanelOpen(false)}
              aria-label="Close room controls"
              className="lg:hidden p-1.5 rounded-md text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>

        <div className="divide-y divide-slate-100 dark:divide-slate-800">
          {agents.map((agent) => {
            const allowed = agent.permissions.groupDiscuss;
            const handle = getHandle(agent.shortTag);
            return (
              <div
                key={agent.id}
                className="px-4 py-3 flex items-center justify-between gap-2.5 hover:bg-slate-50/70 dark:hover:bg-slate-800/40 transition-colors"
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  <span
                    aria-hidden="true"
                    style={{
                      backgroundColor: allowed ? agent.cursorColor : '#94A3B8',
                    }}
                    className="h-8 w-8 rounded-full inline-flex items-center justify-center text-[11px] font-bold text-white shrink-0 transition-colors"
                  >
                    {getInitials(agent.shortTag)}
                  </span>
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-slate-900 dark:text-slate-100 truncate">
                      {agent.name}
                    </p>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate font-mono">
                      @{handle} · {agent.accountLabel}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  {allowed && (
                    <button
                      type="button"
                      onClick={() => {
                        insertMention(agent);
                        setMobilePanelOpen(false);
                      }}
                      title={`Mention @${handle}`}
                      aria-label={`Mention ${agent.shortTag}`}
                      className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-slate-200 dark:border-slate-700 text-slate-500 dark:text-slate-400 hover:text-[#0067C0] hover:border-[#0067C0]/40 transition-colors"
                    >
                      <AtSign className="h-3.5 w-3.5" />
                    </button>
                  )}
                  <input
                    type="checkbox"
                    checked={allowed}
                    onChange={() => onToggleAgentChatPermission(agent.id)}
                    aria-label={`Allow ${agent.name} in group chat`}
                    className="h-4 w-4 accent-[#0067C0] cursor-pointer shrink-0"
                  />
                </div>
              </div>
            );
          })}
        </div>
      </section>

      <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-4">
        <div>
          <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
            Room controls
          </h3>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5 tabular-nums">
            {captureLabel} · ~{savingsPct}% fewer tokens vs full frames
          </p>
        </div>

        <div className="flex items-center justify-between gap-3">
          <div className="min-w-0">
            <p className="text-xs font-medium text-slate-800 dark:text-slate-200">
              Allow agent-to-agent replies
            </p>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Let models debate and divide work before asking you.
            </p>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={efficiency.allowAgentCrossTalk}
            aria-label="Allow agent-to-agent replies"
            onClick={() =>
              onUpdateEfficiency({
                ...efficiency,
                allowAgentCrossTalk: !efficiency.allowAgentCrossTalk,
              })
            }
            className={`relative inline-flex h-5 w-9 shrink-0 rounded-full border-2 border-transparent transition-colors ${
              efficiency.allowAgentCrossTalk ? 'bg-[#0067C0]' : 'bg-slate-300 dark:bg-slate-700'
            }`}
          >
            <span
              aria-hidden="true"
              className={`pointer-events-none inline-block h-4 w-4 rounded-full bg-white shadow transform transition-transform ${
                efficiency.allowAgentCrossTalk ? 'translate-x-4' : 'translate-x-0'
              }`}
            />
          </button>
        </div>

        <label className="block space-y-1.5 text-xs">
          <span className="font-medium text-slate-700 dark:text-slate-300">
            Max agent turns per message
          </span>
          <select
            value={efficiency.maxGroupAutoTurns}
            onChange={(e) =>
              onUpdateEfficiency({
                ...efficiency,
                maxGroupAutoTurns: Number(e.target.value),
              })
            }
            className="w-full h-9 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 pl-3 pr-8 text-xs text-slate-900 dark:text-slate-100"
          >
            <option value={1}>1 turn (lowest usage)</option>
            <option value={2}>2 turns (balanced)</option>
            <option value={3}>3 turns</option>
            <option value={4}>4 turns (deeper review)</option>
          </select>
        </label>

        <label className="block space-y-1.5 text-xs">
          <span className="font-medium text-slate-700 dark:text-slate-300">
            Shared context mode
          </span>
          <select
            value={efficiency.snapshotMode}
            onChange={(e) =>
              onUpdateEfficiency({
                ...efficiency,
                snapshotMode: e.target.value as EfficiencySettings['snapshotMode'],
              })
            }
            className="w-full h-9 rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 pl-3 pr-8 text-xs text-slate-900 dark:text-slate-100"
          >
            <option value="ui_delta">UI-tree delta (~90% fewer tokens)</option>
            <option value="dxgi_game">DXGI game/live frames (60–240 FPS)</option>
            <option value="active_window">Active window crop (~60% fewer)</option>
            <option value="full_frame">Full screen frame</option>
          </select>
        </label>

        {(onClearMessages || onResetMessages) && (
          <div className="pt-3 border-t border-slate-100 dark:border-slate-800 flex items-center gap-2">
            {onResetMessages && (
              <button
                type="button"
                onClick={onResetMessages}
                className="flex-1 inline-flex h-8 items-center justify-center gap-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-[11px] font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors"
              >
                <RotateCcw className="h-3 w-3" /> Reset thread
              </button>
            )}
            {onClearMessages && (
              <button
                type="button"
                onClick={onClearMessages}
                className="flex-1 inline-flex h-8 items-center justify-center gap-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-[11px] font-medium text-slate-600 dark:text-slate-300 hover:text-rose-600 hover:border-rose-200 dark:hover:border-rose-900 transition-colors"
              >
                <Trash2 className="h-3 w-3" /> Clear
              </button>
            )}
          </div>
        )}
      </section>
    </div>
  );

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch lg:h-[calc(100vh-116px)] lg:min-h-[600px]">
      {/* Main Multi-Bot Coordination Room */}
      <div className="lg:col-span-8 flex flex-col rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden shadow-[0_1px_2px_rgba(15,23,42,0.04)] min-h-[600px] lg:min-h-0">
        {/* Room Header */}
        <div className="px-4 sm:px-5 py-3.5 border-b border-slate-200/80 dark:border-slate-800 bg-white/95 dark:bg-slate-900/95 backdrop-blur-sm flex items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-3 min-w-0">
            {/* Overlapping Monogram Avatar Stack */}
            <div className="flex -space-x-2 shrink-0" aria-hidden="true">
              {enabledAgents.slice(0, 4).map((agent, idx) => (
                <span
                  key={agent.id}
                  style={{ backgroundColor: agent.cursorColor }}
                  className={`h-7 w-7 rounded-full ring-2 ring-white dark:ring-slate-900 items-center justify-center text-[9px] font-bold tracking-tight text-white ${
                    idx >= 2 ? 'hidden sm:inline-flex' : 'inline-flex'
                  }`}
                >
                  {getInitials(agent.shortTag)}
                </span>
              ))}
              {enabledAgents.length > 4 && (
                <span className="hidden sm:inline-flex h-7 w-7 rounded-full ring-2 ring-white dark:ring-slate-900 bg-slate-200 dark:bg-slate-700 items-center justify-center text-[10px] font-semibold text-slate-700 dark:text-slate-200 tabular-nums">
                  +{enabledAgents.length - 4}
                </span>
              )}
              {enabledAgents.length > 2 && (
                <span className="inline-flex sm:hidden h-7 w-7 rounded-full ring-2 ring-white dark:ring-slate-900 bg-slate-200 dark:bg-slate-700 items-center justify-center text-[10px] font-semibold text-slate-700 dark:text-slate-200 tabular-nums">
                  +{enabledAgents.length - 2}
                </span>
              )}
            </div>

            <div className="min-w-0">
              <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100 truncate">
                <span className="hidden sm:inline">Multi-agent coordination room</span>
                <span className="sm:hidden">Agent room</span>
              </h2>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate tabular-nums">
                <span className="hidden sm:inline">
                  {enabledAgents.length} permitted · max {efficiency.maxGroupAutoTurns} turns/prompt · {captureLabel} · ~{savingsPct}% saved
                </span>
                <span className="sm:hidden">
                  {enabledAgents.length} bots · ~{savingsPct}% saved
                </span>
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {tokensSavedNote && (
              <span className="hidden xl:inline text-[11px] font-mono text-slate-500 dark:text-slate-400 whitespace-nowrap">
                {tokensSavedNote}
              </span>
            )}
            <button
              type="button"
              onClick={() => setMobilePanelOpen(true)}
              className="lg:hidden inline-flex h-8 items-center gap-1.5 px-2.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              Members
            </button>
          </div>
        </div>

        {/* Error Alert */}
        {errorMessage && (
          <div
            role="alert"
            className="mx-4 mt-3 flex items-start justify-between gap-3 rounded-xl border border-rose-200 dark:border-rose-900 bg-rose-50 dark:bg-rose-950/40 px-3.5 py-2.5 text-xs text-rose-800 dark:text-rose-200 shrink-0"
          >
            <div className="flex items-start gap-2 min-w-0">
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
              <span className="break-words">{errorMessage}</span>
            </div>
            <button
              type="button"
              onClick={onDismissError}
              className="text-xs font-semibold underline whitespace-nowrap shrink-0"
            >
              Dismiss
            </button>
          </div>
        )}

        {/* Message Stream */}
        <div className="flex-1 overflow-y-auto px-4 sm:px-5 py-5 space-y-5 bg-[#FAFBFD] dark:bg-[#0D131F]">
          {messages.length === 0 ? (
            <div className="h-full min-h-[260px] flex flex-col items-center justify-center text-center max-w-md mx-auto space-y-4">
              <div className="flex -space-x-2">
                {enabledAgents.slice(0, 4).map((a) => (
                  <span
                    key={a.id}
                    style={{ backgroundColor: a.cursorColor }}
                    className="h-10 w-10 rounded-full ring-2 ring-[#FAFBFD] dark:ring-[#0D131F] inline-flex items-center justify-center text-xs font-bold text-white"
                  >
                    {getInitials(a.shortTag)}
                  </span>
                ))}
              </div>
              <div>
                <p className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  Start a coordinated thread
                </p>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 leading-relaxed">
                  Tag a specific model with <span className="font-mono text-slate-700 dark:text-slate-200">@handle</span> or give the whole room one goal. Agents propose tasks and wait for your approval before touching your screen.
                </p>
              </div>
              <div className="w-full space-y-1.5 pt-1">
                {QUICK_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    disabled={enabledAgents.length === 0 || sending}
                    onClick={() => submitText(prompt)}
                    className="w-full text-left px-3.5 py-2.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 text-xs text-slate-700 dark:text-slate-200 hover:border-[#0067C0]/50 hover:text-slate-900 dark:hover:text-white transition-colors disabled:opacity-50"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg) => {
              const isUser = msg.senderType === 'user';
              const matchedAgent = agents.find((a) => a.id === msg.senderId);
              const avatarColor = msg.color || matchedAgent?.cursorColor || '#0067C0';
              const initials = getInitials(matchedAgent?.shortTag || msg.senderName);
              const handle = getHandle(matchedAgent?.shortTag || msg.senderName);
              const timeText = formatMessageTime(msg.timestamp);

              if (isUser) {
                return (
                  <div key={msg.id} className="chat-msg-in flex flex-col items-end">
                    <div className="max-w-[88%] sm:max-w-[74%] rounded-2xl rounded-br-sm bg-[#0067C0] px-4 py-2.5 text-[13px] leading-relaxed text-white shadow-sm">
                      <p>{renderMessageText(msg.text, true)}</p>
                    </div>
                    {timeText && (
                      <span className="mt-1 mr-1 text-[10px] font-mono tabular-nums text-slate-400">
                        You · {timeText}
                      </span>
                    )}
                  </div>
                );
              }

              return (
                <article key={msg.id} className="chat-msg-in group flex items-start gap-3">
                  <span
                    aria-hidden="true"
                    style={{ backgroundColor: avatarColor }}
                    className="h-8 w-8 mt-0.5 rounded-full inline-flex items-center justify-center text-[11px] font-bold text-white shrink-0 shadow-sm"
                  >
                    {initials}
                  </span>

                  <div className="min-w-0 flex-1 max-w-[90%] sm:max-w-[82%] space-y-1.5">
                    {/* Sender Header */}
                    <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                      <span className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                        {msg.senderName}
                      </span>
                      <span className="text-[11px] font-mono text-slate-500 dark:text-slate-400">
                        @{handle}
                      </span>
                      {msg.subscriptionLabel && (
                        <span className="text-[11px] text-slate-400 dark:text-slate-500">
                          · {msg.subscriptionLabel}
                        </span>
                      )}
                      {timeText && (
                        <span className="text-[10px] font-mono tabular-nums text-slate-400 ml-auto">
                          {timeText}
                        </span>
                      )}
                    </div>

                    {/* Reply Connector */}
                    {msg.replyTo && (
                      <div className="flex items-center gap-1.5 text-[11px] text-slate-500 dark:text-slate-400">
                        <CornerUpLeft className="h-3 w-3 shrink-0" />
                        <span>Replying to {msg.replyTo}</span>
                      </div>
                    )}

                    {/* Message Surface */}
                    <div className="rounded-2xl rounded-tl-sm border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 px-4 py-3 text-[13px] leading-relaxed text-slate-800 dark:text-slate-100 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
                      <p>{renderMessageText(msg.text, false)}</p>

                      {msg.proposedAction && (
                        <div className="mt-3 pt-3 border-t border-slate-100 dark:border-slate-800 flex flex-wrap items-center justify-between gap-3">
                          <div className="flex items-center gap-2.5 min-w-0">
                            <span className="h-7 w-7 rounded-lg bg-slate-100 dark:bg-slate-800 inline-flex items-center justify-center shrink-0">
                              {msg.proposedAction.riskCategory !== 'none' ? (
                                <ShieldAlert className="h-3.5 w-3.5 text-amber-600 dark:text-amber-400" />
                              ) : (
                                <AppIcon app={msg.proposedAction.targetApp} />
                              )}
                            </span>
                            <div className="min-w-0">
                              <p className="text-xs font-semibold text-slate-900 dark:text-slate-100 truncate">
                                {msg.proposedAction.title}
                              </p>
                              <p className="text-[11px] text-slate-500 dark:text-slate-400 truncate">
                                {msg.proposedAction.targetApp} ·{' '}
                                {getRiskLabel(msg.proposedAction.riskCategory)}
                              </p>
                            </div>
                          </div>

                          {msg.proposedAction.dispatched ? (
                            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-700 dark:text-emerald-400 whitespace-nowrap">
                              <Check className="h-3.5 w-3.5" /> Running on own cursor
                            </span>
                          ) : (
                            <button
                              type="button"
                              onClick={() => onDispatchAction(msg.id, msg.proposedAction!)}
                              className="inline-flex h-8 items-center gap-1.5 px-3 rounded-lg bg-[#0067C0] text-white text-[11px] font-semibold hover:bg-[#0055A0] transition-colors whitespace-nowrap shrink-0"
                            >
                              <Play className="h-3 w-3" /> Approve & launch
                            </button>
                          )}
                        </div>
                      )}
                    </div>

                    {/* Subtle inline reply button */}
                    <div className="flex items-center gap-3 pl-1">
                      <button
                        type="button"
                        onClick={() => handleReplyTo(msg)}
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 transition-colors"
                      >
                        <CornerUpLeft className="h-3 w-3" /> Reply
                      </button>
                    </div>
                  </div>
                </article>
              );
            })
          )}

          {/* Coordinating / typing indicator */}
          {sending && (
            <div className="chat-msg-in flex items-center gap-3" role="status" aria-live="polite">
              <div className="flex -space-x-2 shrink-0">
                {enabledAgents.slice(0, 3).map((agent) => (
                  <span
                    key={agent.id}
                    style={{ backgroundColor: agent.cursorColor }}
                    className="h-7 w-7 rounded-full ring-2 ring-[#FAFBFD] dark:ring-[#0D131F] inline-flex items-center justify-center text-[10px] font-bold text-white"
                  >
                    {getInitials(agent.shortTag)}
                  </span>
                ))}
              </div>
              <div className="inline-flex items-center gap-2 rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 px-3.5 py-2 text-xs text-slate-500 dark:text-slate-400">
                <span>Coordinating across {enabledAgents.length} permitted models</span>
                <span className="inline-flex items-center gap-1" aria-hidden="true">
                  <span className="typing-dot h-1.5 w-1.5 rounded-full bg-slate-400" />
                  <span
                    className="typing-dot h-1.5 w-1.5 rounded-full bg-slate-400"
                    style={{ animationDelay: '150ms' }}
                  />
                  <span
                    className="typing-dot h-1.5 w-1.5 rounded-full bg-slate-400"
                    style={{ animationDelay: '300ms' }}
                  />
                </span>
              </div>
            </div>
          )}

          <div ref={endRef} />
        </div>

        {/* Composer Area */}
        <div className="relative p-3 sm:p-4 border-t border-slate-200/80 dark:border-slate-800 bg-white dark:bg-slate-900 shrink-0 space-y-2.5">
          {/* Live @mention autocomplete popover */}
          {mentionMatches.length > 0 && mentionQuery !== null && (
            <div
              role="listbox"
              aria-label="Mention a permitted agent"
              className="absolute bottom-full left-3 right-3 sm:left-4 sm:right-auto sm:w-80 mb-2 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 shadow-xl overflow-hidden z-20"
            >
              {mentionMatches.map((agent, idx) => (
                <button
                  key={agent.id}
                  type="button"
                  role="option"
                  aria-selected={idx === mentionIndex}
                  onClick={() => insertMention(agent, true)}
                  className={`w-full px-3 py-2 flex items-center gap-2.5 text-left text-xs transition-colors ${
                    idx === mentionIndex
                      ? 'bg-[#0067C0]/10 text-slate-900 dark:text-white'
                      : 'text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800'
                  }`}
                >
                  <span
                    style={{ backgroundColor: agent.cursorColor }}
                    className="h-6 w-6 rounded-full inline-flex items-center justify-center text-[10px] font-bold text-white shrink-0"
                  >
                    {getInitials(agent.shortTag)}
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="font-semibold truncate">{agent.name}</p>
                    <p className="text-[11px] font-mono text-slate-500 dark:text-slate-400 truncate">
                      @{getHandle(agent.shortTag)} · {agent.model}
                    </p>
                  </div>
                </button>
              ))}
            </div>
          )}

          {/* Quick @mention bar */}
          {enabledAgents.length > 0 && (
            <div className="flex items-center gap-1.5 overflow-x-auto pb-0.5">
              <span className="text-[11px] text-slate-400 shrink-0 mr-1">Tag:</span>
              {enabledAgents.map((agent) => {
                const handle = getHandle(agent.shortTag);
                return (
                  <button
                    key={agent.id}
                    type="button"
                    onClick={() => insertMention(agent)}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[11px] font-medium text-slate-600 dark:text-slate-300 bg-slate-100/80 dark:bg-slate-800/80 hover:bg-[#0067C0]/10 hover:text-[#0067C0] dark:hover:text-sky-300 transition-colors whitespace-nowrap shrink-0"
                  >
                    <span
                      aria-hidden="true"
                      style={{ backgroundColor: agent.cursorColor }}
                      className="h-2 w-2 rounded-full shrink-0"
                    />
                    @{handle}
                  </button>
                );
              })}
            </div>
          )}

          {/* Active Reply Banner */}
          {replyTarget && (
            <div className="flex items-center justify-between gap-2 px-3 py-1.5 rounded-lg bg-slate-100 dark:bg-slate-800 text-[11px] text-slate-600 dark:text-slate-300">
              <span className="flex items-center gap-1.5 truncate">
                <CornerUpLeft className="h-3 w-3 shrink-0 text-[#0067C0]" />
                Replying to <strong className="text-slate-900 dark:text-slate-100">{replyTarget.senderName}</strong>
              </span>
              <button
                type="button"
                aria-label="Cancel reply"
                onClick={() => setReplyTarget(null)}
                className="p-0.5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          {/* Rounded Multi-Bot Composer */}
          <form
            onSubmit={handleSubmit}
            className="flex items-center gap-2 rounded-2xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/70 pl-4 pr-2 py-1.5 focus-within:border-[#0067C0] focus-within:ring-2 focus-within:ring-[#0067C0]/15 transition-all"
          >
            <input
              ref={inputRef}
              type="text"
              aria-label="Message permitted agents"
              value={draft}
              onChange={(e) => handleDraftChange(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={
                enabledAgents.length === 0
                  ? 'Allow at least one agent in Room members to chat'
                  : 'Ask the room or type @ to tag a model...'
              }
              disabled={enabledAgents.length === 0}
              className="w-full min-w-0 h-9 bg-transparent text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none"
            />
            <button
              type="submit"
              aria-label={sending ? 'Coordinating responses' : 'Send message'}
              disabled={!draft.trim() || enabledAgents.length === 0 || sending}
              className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-[#0067C0] text-white hover:bg-[#0055A0] disabled:opacity-40 disabled:cursor-not-allowed transition-colors shrink-0"
            >
              <ArrowUp className="h-4 w-4" />
            </button>
          </form>
        </div>
      </div>

      {/* Desktop Right Rail */}
      <aside className="hidden lg:block lg:col-span-4 overflow-y-auto pr-0.5">
        {railContent}
      </aside>

      {/* Mobile Drawer for Room Members & Controls */}
      {mobilePanelOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex justify-end">
          <div
            className="fixed inset-0 bg-slate-950/50 backdrop-blur-[1px]"
            onClick={() => setMobilePanelOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative z-10 w-80 max-w-[90vw] h-full overflow-y-auto bg-[#F4F5F7] dark:bg-[#0B0F17] p-4 shadow-2xl">
            {railContent}
          </aside>
        </div>
      )}
    </div>
  );
}
