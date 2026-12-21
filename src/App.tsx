import { Menu, Moon, Sun } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Sidebar } from './components/Sidebar';
import { StudioView } from './components/StudioView';
import { GroupChatView } from './components/GroupChatView';
import { AgentsView } from './components/AgentsView';
import { BridgeView } from './components/BridgeView';
import { HistoryView } from './components/HistoryView';
import { SafetyView } from './components/SafetyView';
import {
  CURSOR_PALETTE,
  DEFAULT_PERMISSIONS,
  INITIAL_AGENTS,
  INITIAL_DESKTOP_FILES,
  INITIAL_EFFICIENCY,
  INITIAL_GROUP_MESSAGES,
  INITIAL_PROACTIVE_SUGGESTIONS,
  INITIAL_ROUTING,
  INITIAL_SAFETY_POLICY,
  INITIAL_SESSIONS,
  INITIAL_TERMINAL_LINES,
  PROVIDER_LABELS,
  STARTER_WORKFLOWS,
} from './data/defaults';
import type {
  AgentConnectionState,
  AgentProfile,
  AgentStep,
  AgentWorkerCursor,
  DesktopFileItem,
  DesktopMode,
  DesktopWindowId,
  EfficiencySettings,
  GroupChatMessage,
  NavSection,
  ProactiveSuggestion,
  RiskCategory,
  RoutingConfig,
  SafetyPolicy,
  SessionRecord,
  SessionStatus,
  StarterWorkflow,
  TerminalLine,
} from './types';
import {
  createWorkerStepsForApp,
  parseAgentPlanResponse,
  shouldRequireApproval,
} from './utils/agentLogic';

const STORAGE_KEYS = {
  agents: 'opendive.agents.v2',
  safety: 'opendive.safety.v2',
  routing: 'opendive.routing.v2',
  sessions: 'opendive.sessions.v2',
  efficiency: 'opendive.efficiency.v2',
  groupChat: 'opendive.groupchat.v2',
  dark: 'opendive.dark.v1',
};

function readStorage<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return fallback;
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

function hydrateAgents(stored: AgentProfile[]): AgentProfile[] {
  return stored.map((a, idx) => ({
    ...a,
    shortTag: a.shortTag || a.name.split(' ')[0].slice(0, 14),
    cursorColor: a.cursorColor || CURSOR_PALETTE[idx % CURSOR_PALETTE.length],
    accountLabel: a.accountLabel || a.subscriptionLabel || 'Default account',
    permissions: { ...DEFAULT_PERMISSIONS, ...(a.permissions ?? {}) },
  }));
}

const SECTION_TITLES: Record<NavSection, string> = {
  studio: 'Live Studio',
  chat: 'Group Chat',
  agents: 'Agents',
  bridge: 'Windows Bridge',
  history: 'History',
  safety: 'Safety & Usage',
};

export default function App() {
  const [activeSection, setActiveSection] = useState<NavSection>('studio');
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const [agents, setAgents] = useState<AgentProfile[]>(() =>
    hydrateAgents(readStorage(STORAGE_KEYS.agents, INITIAL_AGENTS)),
  );
  const [safetyPolicy, setSafetyPolicy] = useState<SafetyPolicy>(() =>
    readStorage(STORAGE_KEYS.safety, INITIAL_SAFETY_POLICY),
  );
  const [efficiency, setEfficiency] = useState<EfficiencySettings>(() => ({
    ...INITIAL_EFFICIENCY,
    ...readStorage(STORAGE_KEYS.efficiency, INITIAL_EFFICIENCY),
  }));
  const [routing, setRouting] = useState<RoutingConfig>(() =>
    readStorage(STORAGE_KEYS.routing, INITIAL_ROUTING),
  );
  const [sessions, setSessions] = useState<SessionRecord[]>(() =>
    readStorage(STORAGE_KEYS.sessions, INITIAL_SESSIONS),
  );
  const [groupMessages, setGroupMessages] = useState<GroupChatMessage[]>(() =>
    readStorage(STORAGE_KEYS.groupChat, INITIAL_GROUP_MESSAGES),
  );
  const [darkMode, setDarkMode] = useState<boolean>(() =>
    readStorage(STORAGE_KEYS.dark, false),
  );

  const activeAgent = agents.find((a) => a.isDefault) ?? agents[0];

  const [mode, setMode] = useState<DesktopMode>(safetyPolicy.defaultMode);
  const [activeWindow, setActiveWindow] = useState<DesktopWindowId>('explorer');
  const [files, setFiles] = useState<DesktopFileItem[]>(INITIAL_DESKTOP_FILES);
  const [terminalLines, setTerminalLines] = useState<TerminalLine[]>(INITIAL_TERMINAL_LINES);
  const [dnsEnabled, setDnsEnabled] = useState(false);
  const [emailSent, setEmailSent] = useState(false);

  const [steps, setSteps] = useState<AgentStep[]>([]);
  const [planSummary, setPlanSummary] = useState('');
  const [planSource, setPlanSource] = useState<'live_ai' | 'walkthrough' | null>(null);
  const [currentStepIndex, setCurrentStepIndex] = useState(-1);
  const [runState, setRunState] = useState<
    'idle' | 'planning' | 'running' | 'paused_override' | 'awaiting_approval'
  >('idle');
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [workers, setWorkers] = useState<AgentWorkerCursor[]>([]);
  const [proactiveSuggestions, setProactiveSuggestions] = useState<ProactiveSuggestion[]>(
    INITIAL_PROACTIVE_SUGGESTIONS,
  );
  const [chatSending, setChatSending] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const [tokensSavedNote, setTokensSavedNote] = useState<string | null>(null);

  const runMetaRef = useRef<{
    command: string;
    startedAtMs: number;
    source: SessionRecord['source'];
    overrides: number;
    approvals: number;
  } | null>(null);

  const timerRef = useRef<number | null>(null);
  const workerTimersRef = useRef<Record<string, number>>({});

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEYS.agents, JSON.stringify(agents));
    } catch {
      // ignore quota failures
    }
  }, [agents]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEYS.safety, JSON.stringify(safetyPolicy));
    } catch {
      // ignore quota failures
    }
  }, [safetyPolicy]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEYS.efficiency, JSON.stringify(efficiency));
    } catch {
      // ignore quota failures
    }
  }, [efficiency]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEYS.routing, JSON.stringify(routing));
    } catch {
      // ignore quota failures
    }
  }, [routing]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEYS.sessions, JSON.stringify(sessions));
    } catch {
      // ignore quota failures
    }
  }, [sessions]);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEYS.groupChat, JSON.stringify(groupMessages));
    } catch {
      // ignore quota failures
    }
  }, [groupMessages]);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', darkMode);
    try {
      localStorage.setItem(STORAGE_KEYS.dark, JSON.stringify(darkMode));
    } catch {
      // ignore quota failures
    }
  }, [darkMode]);

  const clearTimer = () => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  };

  const clearAllWorkerTimers = () => {
    Object.values(workerTimersRef.current).forEach((t) => window.clearTimeout(t));
    workerTimersRef.current = {};
  };

  useEffect(() => {
    return () => {
      clearTimer();
      clearAllWorkerTimers();
    };
  }, []);

  const applyStepSideEffects = useCallback((step: AgentStep, stealFocus = true) => {
    if (stealFocus) {
      setActiveWindow(step.targetApp === 'desktop' ? 'explorer' : step.targetApp);
    }

    if (step.actionType === 'command' && step.typedText) {
      setTerminalLines((prev) => [
        ...prev,
        { id: `cmd-${Date.now()}-${Math.random()}`, text: `PS C:\\Users\\Admin> ${step.typedText}`, kind: 'prompt' },
        { id: `out-${Date.now()}-${Math.random()}`, text: step.resultNote, kind: 'success' },
      ]);
    }

    if (step.targetApp === 'explorer' && step.title.toLowerCase().includes('folder')) {
      setFiles((prev) =>
        prev.some((f) => f.name === 'Finance')
          ? prev
          : [
              {
                id: `f-new-${Date.now()}-${Math.random()}`,
                name: 'Finance',
                kind: 'folder',
                size: '0 items',
                modified: 'Just now',
              },
              ...prev,
            ],
      );
    }

    if (step.riskCategory === 'file_delete') {
      setFiles((prev) => prev.filter((f) => !f.name.includes('Old_Temp_Export')));
    }

    if (step.riskCategory === 'system_config') {
      setDnsEnabled(true);
    }

    if (step.riskCategory === 'external_message') {
      setEmailSent(true);
    }
  }, []);

  const finalizeSession = useCallback(
    (finalSteps: AgentStep[], status: SessionStatus, customAgent?: AgentProfile, customCommand?: string, source?: SessionRecord['source']) => {
      const meta = runMetaRef.current;
      const usedAgent = customAgent ?? activeAgent;
      const record: SessionRecord = {
        id: `ses-${Date.now()}-${Math.floor(Math.random() * 1000)}`,
        command: customCommand ?? meta?.command ?? 'Desktop task',
        agentName: usedAgent.name,
        providerLabel: PROVIDER_LABELS[usedAgent.provider],
        mode,
        source: source ?? meta?.source ?? 'walkthrough',
        status,
        startedAt: new Date(meta?.startedAtMs ?? Date.now()).toISOString(),
        durationSec: Math.max(1, Math.round((Date.now() - (meta?.startedAtMs ?? Date.now() - 2000)) / 1000)),
        overridesCount: meta?.overrides ?? 0,
        approvalsCount: meta?.approvals ?? 0,
        steps: finalSteps,
      };
      setSessions((prev) => [record, ...prev].slice(0, 50));
      if (!customCommand) {
        runMetaRef.current = null;
      }
    },
    [activeAgent, mode],
  );

  // Launch an independent non-hijacking virtual cursor + keyboard worker
  const launchWorker = useCallback(
    (
      agent: AgentProfile,
      taskTitle: string,
      workerSteps: AgentStep[],
      source: SessionRecord['source'] = 'proactive',
    ) => {
      if (workerTimersRef.current[agent.id]) {
        window.clearTimeout(workerTimersRef.current[agent.id]);
      }

      const firstStep = workerSteps[0];
      if (!firstStep) return;

      const workerBase: AgentWorkerCursor = {
        agentId: agent.id,
        agentName: agent.name,
        shortTag: agent.shortTag,
        accountLabel: agent.accountLabel,
        color: agent.cursorColor,
        taskTitle,
        targetApp: firstStep.targetApp,
        x: firstStep.x,
        y: firstStep.y,
        activeKeyPreview: firstStep.typedText || firstStep.shortcut,
        status: firstStep.typedText ? 'typing' : 'working',
        stepIndex: 0,
        totalSteps: workerSteps.length,
        steps: workerSteps,
        startedAtMs: Date.now(),
      };

      setWorkers((prev) => [...prev.filter((w) => w.agentId !== agent.id), workerBase]);

      const advance = (idx: number) => {
        if (idx >= workerSteps.length) {
          setWorkers((prev) => prev.filter((w) => w.agentId !== agent.id));
          delete workerTimersRef.current[agent.id];
          finalizeSession(
            workerSteps.map((s) => ({ ...s, status: 'completed' })),
            'completed',
            agent,
            taskTitle,
            source,
          );
          return;
        }

        const step = workerSteps[idx];
        setWorkers((prev) =>
          prev.map((w) =>
            w.agentId === agent.id
              ? {
                  ...w,
                  targetApp: step.targetApp,
                  x: step.x,
                  y: step.y,
                  activeKeyPreview: step.typedText || step.shortcut,
                  status: step.typedText ? 'typing' : 'working',
                  stepIndex: idx,
                }
              : w,
          ),
        );

        workerTimersRef.current[agent.id] = window.setTimeout(() => {
          applyStepSideEffects(step, false); // never steal user's active focus!
          advance(idx + 1);
        }, 2200);
      };

      workerTimersRef.current[agent.id] = window.setTimeout(() => {
        applyStepSideEffects(firstStep, false);
        advance(1);
      }, 2200);
    },
    [applyStepSideEffects, finalizeSession],
  );

  const handleLaunchParallelTeam = () => {
    setMode('co_work');
    setActiveSection('studio');
    setErrorMessage(null);

    const team = [
      {
        agent: agents.find((a) => a.id === 'agent-gemini') ?? agents[0],
        app: 'explorer' as const,
        title: 'Create Finance folder & index files',
      },
      {
        agent: agents.find((a) => a.id === 'agent-openai-codex') ?? agents[1 % agents.length],
        app: 'powershell' as const,
        title: 'Scan %TEMP% cache in background',
      },
      {
        agent: agents.find((a) => a.id === 'agent-claude-mcp') ?? agents[2 % agents.length],
        app: 'browser' as const,
        title: 'Review Q4 budget draft attachment',
      },
    ];

    const usedIds = new Set<string>();
    team.forEach((member, idx) => {
      if (usedIds.has(member.agent.id)) return;
      usedIds.add(member.agent.id);
      const wSteps = createWorkerStepsForApp(member.app, member.title);
      // Slight coordinate stagger so every cursor label is super easy to read
      const offsetSteps = wSteps.map((s) => ({
        ...s,
        x: Math.min(86, Math.max(12, s.x + (idx === 2 ? -10 : 0))),
        y: Math.min(78, Math.max(18, s.y + (idx === 2 ? 12 : 0))),
      }));
      launchWorker(member.agent, member.title, offsetSteps, 'walkthrough');
    });
  };

  const handleStopWorker = (agentId: string) => {
    if (workerTimersRef.current[agentId]) {
      window.clearTimeout(workerTimersRef.current[agentId]);
      delete workerTimersRef.current[agentId];
    }
    setWorkers((prev) => prev.filter((w) => w.agentId !== agentId));
  };

  const handleApproveSuggestion = (suggestion: ProactiveSuggestion) => {
    const agent = agents.find((a) => a.id === suggestion.agentId) ?? activeAgent;
    const preparedSteps: AgentStep[] = suggestion.steps.map((s, i) => ({
      ...s,
      id: `${suggestion.id}-${Date.now()}-${i}`,
      status: 'pending',
    }));
    setProactiveSuggestions((prev) =>
      prev.map((p) => (p.id === suggestion.id ? { ...p, dismissed: true } : p)),
    );
    setMode('co_work');
    launchWorker(agent, suggestion.title, preparedSteps, 'proactive');
  };

  const handleDismissSuggestion = (suggestionId: string) => {
    setProactiveSuggestions((prev) =>
      prev.map((p) => (p.id === suggestionId ? { ...p, dismissed: true } : p)),
    );
  };

  const scheduleStepAdvance = useCallback(
    (stepList: AgentStep[], index: number) => {
      clearTimer();
      if (index < 0 || index >= stepList.length) {
        setRunState('idle');
        setCurrentStepIndex(-1);
        finalizeSession(stepList, 'completed');
        return;
      }

      const step = stepList[index];
      setCurrentStepIndex(index);
      if (mode !== 'co_work') {
        setActiveWindow(step.targetApp === 'desktop' ? 'explorer' : step.targetApp);
      }

      if (shouldRequireApproval(step.riskCategory, safetyPolicy)) {
        const pausedList = stepList.map((s, i) =>
          i === index ? { ...s, status: 'awaiting_approval' as const } : s,
        );
        setSteps(pausedList);
        setRunState('awaiting_approval');
        return;
      }

      const activeList = stepList.map((s, i) =>
        i === index ? { ...s, status: 'active' as const } : s,
      );
      setSteps(activeList);
      setRunState('running');

      timerRef.current = window.setTimeout(() => {
        applyStepSideEffects(step, mode !== 'co_work');
        const completedList = activeList.map((s, i) =>
          i === index ? { ...s, status: 'completed' as const } : s,
        );
        setSteps(completedList);
        scheduleStepAdvance(completedList, index + 1);
      }, 1500);
    },
    [applyStepSideEffects, finalizeSession, mode, safetyPolicy],
  );

  const handleRunWorkflow = (workflow: StarterWorkflow) => {
    clearTimer();
    setErrorMessage(null);
    const preparedSteps: AgentStep[] = workflow.steps.map((s, idx) => ({
      ...s,
      id: `${workflow.id}-${Date.now()}-${idx}`,
      status: 'pending',
    }));

    if (mode === 'co_work') {
      launchWorker(activeAgent, workflow.title, preparedSteps, 'walkthrough');
      return;
    }

    runMetaRef.current = {
      command: workflow.title,
      startedAtMs: Date.now(),
      source: 'walkthrough',
      overrides: 0,
      approvals: 0,
    };
    setPlanSummary(workflow.summary);
    setPlanSource('walkthrough');
    setSteps(preparedSteps);
    scheduleStepAdvance(preparedSteps, 0);
  };

  const handleRunCommand = async (command: string) => {
    clearTimer();
    setErrorMessage(null);

    if (activeAgent.provider !== 'gemini_builtin') {
      const targetApp: DesktopWindowId = /powershell|terminal|temp|cache|cmd/i.test(command)
        ? 'powershell'
        : /mail|email|browser|draft/i.test(command)
          ? 'browser'
          : /update|settings|dns/i.test(command)
            ? 'settings'
            : 'explorer';
      const wSteps = createWorkerStepsForApp(targetApp, command.slice(0, 48));
      setMode('co_work');
      launchWorker(activeAgent, command.slice(0, 48), wSteps, 'walkthrough');
      return;
    }

    setRunState('planning');
    setSteps([]);
    setPlanSummary('');
    setPlanSource('live_ai');
    setCurrentStepIndex(-1);

    try {
      const response = await fetch('/api/agent/plan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          command,
          mode: mode === 'guide' ? 'guide' : 'control',
          activeWindow,
        }),
      });
      const data = await response.json();

      if (!response.ok) {
        setRunState('idle');
        setPlanSource(null);
        setErrorMessage(data?.error || 'Failed to plan steps with Built-in Gemini Engine.');
        return;
      }

      const parsed = parseAgentPlanResponse(data);
      if (!parsed) {
        setRunState('idle');
        setPlanSource(null);
        setErrorMessage('Received an invalid plan format from the server. Please try again.');
        return;
      }

      if (mode === 'co_work') {
        setRunState('idle');
        setPlanSummary(parsed.summary);
        setSteps(parsed.steps);
        launchWorker(activeAgent, command.slice(0, 48), parsed.steps, 'live_ai');
        return;
      }

      runMetaRef.current = {
        command,
        startedAtMs: Date.now(),
        source: 'live_ai',
        overrides: 0,
        approvals: 0,
      };
      setPlanSummary(parsed.summary);
      setSteps(parsed.steps);
      scheduleStepAdvance(parsed.steps, 0);
    } catch {
      setRunState('idle');
      setPlanSource(null);
      setErrorMessage('Could not reach the PaneChorus planning server. Check your connection and retry.');
    }
  };

  const handleGroupSend = async (text: string, participantIds: string[]) => {
    setChatError(null);
    const userMsg: GroupChatMessage = {
      id: `gm-u-${Date.now()}`,
      senderId: 'user',
      senderName: 'You',
      senderType: 'user',
      text,
      timestamp: new Date().toISOString(),
    };
    const nextHistory = [...groupMessages, userMsg];
    setGroupMessages(nextHistory);
    setChatSending(true);

    const participants = agents
      .filter((a) => participantIds.includes(a.id))
      .map((a) => ({
        id: a.id,
        name: a.name,
        provider: a.provider,
        role: a.notes,
      }));

    try {
      const response = await fetch('/api/group/turn', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          prompt: text,
          participants,
          recentMessages: nextHistory
            .slice(efficiency.contextWindow === 'compact' ? -6 : -12)
            .map((m) => ({ senderName: m.senderName, text: m.text })),
          allowCrossTalk: efficiency.allowAgentCrossTalk,
          maxTurns: efficiency.maxGroupAutoTurns,
          snapshotMode: efficiency.snapshotMode,
        }),
      });
      const data = await response.json();

      if (!response.ok) {
        setChatError(data?.error || 'Group chat request failed.');
        return;
      }

      if (typeof data.tokensSavedNote === 'string') {
        setTokensSavedNote(data.tokensSavedNote);
      }

      const incoming: GroupChatMessage[] = (Array.isArray(data.messages) ? data.messages : []).map(
        (m: Record<string, unknown>, idx: number) => {
          const matchedAgent =
            agents.find((a) => a.id === m.agentId) ??
            agents.find((a) => a.name === m.senderName) ??
            agents[0];
          const hasProposal =
            typeof m.proposedActionTitle === 'string' && m.proposedActionTitle.trim().length > 0;
          return {
            id: `gm-a-${Date.now()}-${idx}`,
            senderId: matchedAgent.id,
            senderName: matchedAgent.name,
            senderType: 'agent',
            color: matchedAgent.cursorColor,
            subscriptionLabel: matchedAgent.accountLabel,
            replyTo: typeof m.replyTo === 'string' ? m.replyTo : undefined,
            text: typeof m.text === 'string' ? m.text : 'Ready to help.',
            timestamp: new Date().toISOString(),
            proposedAction: hasProposal
              ? {
                  title: String(m.proposedActionTitle),
                  targetApp: (['explorer', 'powershell', 'browser', 'settings'].includes(
                    String(m.proposedTargetApp),
                  )
                    ? String(m.proposedTargetApp)
                    : 'explorer') as DesktopWindowId,
                  riskCategory: (['none', 'file_delete', 'admin_shell', 'external_message', 'system_config'].includes(
                    String(m.proposedRisk),
                  )
                    ? String(m.proposedRisk)
                    : 'none') as RiskCategory,
                  agentId: matchedAgent.id,
                }
              : undefined,
          };
        },
      );

      if (incoming.length > 0) {
        setGroupMessages((prev) => [...prev, ...incoming]);
      }
    } catch {
      setChatError('Could not reach PaneChorus group coordination server.');
    } finally {
      setChatSending(false);
    }
  };

  const handleDispatchGroupAction = (
    messageId: string,
    action: {
      agentId: string;
      title: string;
      targetApp: DesktopWindowId;
      riskCategory: RiskCategory;
    },
  ) => {
    const agent = agents.find((a) => a.id === action.agentId) ?? activeAgent;
    const workerSteps = createWorkerStepsForApp(
      action.targetApp,
      action.title,
      action.riskCategory,
    );
    setGroupMessages((prev) =>
      prev.map((m) =>
        m.id === messageId && m.proposedAction
          ? { ...m, proposedAction: { ...m.proposedAction, dispatched: true } }
          : m,
      ),
    );
    setMode('co_work');
    setActiveSection('studio');
    launchWorker(agent, action.title, workerSteps, 'group_chat');
  };

  const handleToggleAgentChatPermission = (agentId: string) => {
    setAgents((prev) =>
      prev.map((a) =>
        a.id === agentId
          ? {
              ...a,
              permissions: {
                ...a.permissions,
                groupDiscuss: !a.permissions.groupDiscuss,
              },
            }
          : a,
      ),
    );
  };

  const handlePointerOverride = () => {
    if (runState !== 'running') return;
    clearTimer();
    if (runMetaRef.current) {
      runMetaRef.current.overrides += 1;
    }
    setRunState('paused_override');
  };

  const handleResumeRun = () => {
    if (currentStepIndex < 0) {
      setRunState('idle');
      return;
    }
    scheduleStepAdvance(steps, currentStepIndex);
  };

  const handleStopRun = () => {
    clearTimer();
    if (steps.length > 0 && runMetaRef.current) {
      const status: SessionStatus = runState === 'paused_override' ? 'paused' : 'stopped';
      finalizeSession(steps, status);
    }
    setRunState('idle');
    setCurrentStepIndex(-1);
  };

  const handleApproveStep = () => {
    if (currentStepIndex < 0 || currentStepIndex >= steps.length) return;
    if (runMetaRef.current) {
      runMetaRef.current.approvals += 1;
    }
    const step = steps[currentStepIndex];
    applyStepSideEffects(step);
    const updated = steps.map((s, i) =>
      i === currentStepIndex ? { ...s, status: 'completed' as const } : s,
    );
    setSteps(updated);
    scheduleStepAdvance(updated, currentStepIndex + 1);
  };

  const handleDenyStep = () => {
    if (currentStepIndex < 0 || currentStepIndex >= steps.length) return;
    const updated = steps.map((s, i) =>
      i === currentStepIndex
        ? { ...s, status: 'denied' as const, resultNote: 'Blocked by user safety approval.' }
        : s,
    );
    setSteps(updated);
    finalizeSession(updated, 'denied');
    setRunState('idle');
    setCurrentStepIndex(-1);
  };

  const handleResetDesktop = () => {
    clearTimer();
    clearAllWorkerTimers();
    runMetaRef.current = null;
    setWorkers([]);
    setRunState('idle');
    setSteps([]);
    setPlanSummary('');
    setPlanSource(null);
    setCurrentStepIndex(-1);
    setErrorMessage(null);
    setActiveWindow('explorer');
    setFiles(INITIAL_DESKTOP_FILES);
    setTerminalLines(INITIAL_TERMINAL_LINES);
    setProactiveSuggestions(INITIAL_PROACTIVE_SUGGESTIONS);
    setDnsEnabled(false);
    setEmailSent(false);
  };

  const handleSetDefaultAgent = (id: string) => {
    setAgents((prev) => prev.map((a) => ({ ...a, isDefault: a.id === id })));
  };

  const handleSaveAgent = (saved: AgentProfile) => {
    setAgents((prev) => {
      const exists = prev.some((a) => a.id === saved.id);
      if (exists) {
        return prev.map((a) => (a.id === saved.id ? saved : a));
      }
      return [...prev, saved];
    });
  };

  const handleDeleteAgent = (id: string) => {
    setAgents((prev) => {
      const next = prev.filter((a) => a.id !== id);
      if (next.length > 0 && !next.some((a) => a.isDefault)) {
        next[0] = { ...next[0], isDefault: true };
      }
      return next;
    });
  };

  const handleDuplicateAgent = (agent: AgentProfile) => {
    const copy: AgentProfile = {
      ...agent,
      id: `agent-${Date.now()}`,
      name: `${agent.name} Copy`.slice(0, 48),
      shortTag: `${agent.shortTag}2`.slice(0, 14),
      cursorColor: CURSOR_PALETTE[agents.length % CURSOR_PALETTE.length],
      isDefault: false,
    };
    setAgents((prev) => [...prev, copy]);
  };

  const handleUpdateAgentStatus = (
    id: string,
    status: AgentConnectionState,
    message: string,
    checkedAt?: string,
  ) => {
    setAgents((prev) =>
      prev.map((a) =>
        a.id === id
          ? {
              ...a,
              lastStatus: status,
              lastMessage: message,
              lastCheckedAt: checkedAt ?? a.lastCheckedAt,
            }
          : a,
      ),
    );
  };

  return (
    <div className="min-h-screen flex bg-[#F4F5F7] dark:bg-[#0B0F17] text-slate-900 dark:text-slate-100">
      <Sidebar
        activeSection={activeSection}
        onSelect={setActiveSection}
        activeAgent={activeAgent}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
        sessionsCount={sessions.length}
        agentsCount={agents.length}
        chatCount={groupMessages.length}
      />

      <div className="flex-1 min-w-0 flex flex-col">
        <header className="h-16 px-4 sm:px-6 border-b border-slate-200/80 dark:border-slate-800 bg-white/95 dark:bg-slate-900/95 backdrop-blur-md flex items-center justify-between gap-4 sticky top-0 z-30">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              aria-label="Open navigation menu"
              onClick={() => setMobileMenuOpen(true)}
              className="lg:hidden inline-flex h-9 w-9 items-center justify-center rounded-md border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 shrink-0"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="flex items-center gap-2 text-sm min-w-0">
              <span className="text-slate-500 dark:text-slate-400 hidden sm:inline whitespace-nowrap">
                PaneChorus
              </span>
              <span className="text-slate-300 dark:text-slate-600 hidden sm:inline" aria-hidden="true">
                /
              </span>
              <h1 className="font-semibold text-slate-900 dark:text-slate-100 truncate">
                {SECTION_TITLES[activeSection]}
              </h1>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              aria-label={darkMode ? 'Switch to light mode' : 'Switch to dark mode'}
              onClick={() => setDarkMode((d) => !d)}
              className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
            >
              {darkMode ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            {activeSection !== 'bridge' && (
              <button
                type="button"
                onClick={() => setActiveSection('bridge')}
                className="inline-flex h-9 items-center px-3.5 rounded-md bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 text-xs font-semibold hover:opacity-90 transition-opacity whitespace-nowrap shrink-0"
              >
                Windows Bridge
              </button>
            )}
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 max-w-[1360px] w-full mx-auto">
          {activeSection === 'studio' && (
            <StudioView
              agents={agents}
              activeAgent={activeAgent}
              onChangeActiveAgent={handleSetDefaultAgent}
              mode={mode}
              onChangeMode={setMode}
              activeWindow={activeWindow}
              onSelectWindow={setActiveWindow}
              files={files}
              terminalLines={terminalLines}
              dnsEnabled={dnsEnabled}
              emailSent={emailSent}
              steps={steps}
              planSummary={planSummary}
              planSource={planSource}
              currentStepIndex={currentStepIndex}
              workers={workers}
              proactiveSuggestions={proactiveSuggestions}
              efficiency={efficiency}
              runState={runState}
              errorMessage={errorMessage}
              onDismissError={() => setErrorMessage(null)}
              starterWorkflows={STARTER_WORKFLOWS}
              safetyPolicy={safetyPolicy}
              onRunCommand={handleRunCommand}
              onRunWorkflow={handleRunWorkflow}
              onLaunchParallelTeam={handleLaunchParallelTeam}
              onStopWorker={handleStopWorker}
              onApproveSuggestion={handleApproveSuggestion}
              onDismissSuggestion={handleDismissSuggestion}
              onPointerOverride={handlePointerOverride}
              onResumeRun={handleResumeRun}
              onStopRun={handleStopRun}
              onApproveStep={handleApproveStep}
              onDenyStep={handleDenyStep}
              onResetDesktop={handleResetDesktop}
            />
          )}

          {activeSection === 'chat' && (
            <GroupChatView
              agents={agents}
              messages={groupMessages}
              efficiency={efficiency}
              onUpdateEfficiency={setEfficiency}
              onToggleAgentChatPermission={handleToggleAgentChatPermission}
              onSendMessage={handleGroupSend}
              onDispatchAction={handleDispatchGroupAction}
              onClearMessages={() => {
                setGroupMessages([]);
                setChatError(null);
              }}
              onResetMessages={() => {
                setGroupMessages(INITIAL_GROUP_MESSAGES);
                setChatError(null);
              }}
              sending={chatSending}
              errorMessage={chatError}
              onDismissError={() => setChatError(null)}
              tokensSavedNote={tokensSavedNote}
            />
          )}

          {activeSection === 'agents' && (
            <AgentsView
              agents={agents}
              routing={routing}
              efficiency={efficiency}
              onUpdateRouting={setRouting}
              onSaveAgent={handleSaveAgent}
              onDeleteAgent={handleDeleteAgent}
              onSetDefault={handleSetDefaultAgent}
              onDuplicateAgent={handleDuplicateAgent}
              onUpdateAgentStatus={handleUpdateAgentStatus}
            />
          )}

          {activeSection === 'bridge' && (
            <BridgeView
              agents={agents}
              activeAgent={activeAgent}
              safetyPolicy={safetyPolicy}
              routing={routing}
              efficiency={efficiency}
            />
          )}

          {activeSection === 'history' && (
            <HistoryView
              sessions={sessions}
              onClearHistory={() => setSessions([])}
            />
          )}

          {activeSection === 'safety' && (
            <SafetyView
              policy={safetyPolicy}
              onChangePolicy={setSafetyPolicy}
              efficiency={efficiency}
              onChangeEfficiency={setEfficiency}
              darkMode={darkMode}
              onToggleDarkMode={() => setDarkMode((d) => !d)}
            />
          )}
        </main>
      </div>
    </div>
  );
}
