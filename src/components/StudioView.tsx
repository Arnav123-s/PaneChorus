import {
  AlertCircle,
  CheckCircle2,
  Circle,
  Mic,
  MicOff,
  MonitorUp,
  Play,
  RotateCcw,
  Send,
  ShieldAlert,
  Square,
  Users,
  X,
  XCircle,
} from 'lucide-react';
import { useRef, useState } from 'react';
import type {
  AgentProfile,
  AgentStep,
  AgentWorkerCursor,
  DesktopFileItem,
  DesktopMode,
  DesktopWindowId,
  EfficiencySettings,
  ProactiveSuggestion,
  SafetyPolicy,
  StarterWorkflow,
  TerminalLine,
} from '../types';
import { PROVIDER_LABELS } from '../data/defaults';
import { estimateTokenSavingsPercent, getRiskLabel } from '../utils/agentLogic';
import { WindowsCanvas } from './WindowsCanvas';

interface StudioViewProps {
  agents: AgentProfile[];
  activeAgent: AgentProfile;
  onChangeActiveAgent: (id: string) => void;
  mode: DesktopMode;
  onChangeMode: (mode: DesktopMode) => void;
  activeWindow: DesktopWindowId;
  onSelectWindow: (win: DesktopWindowId) => void;
  files: DesktopFileItem[];
  terminalLines: TerminalLine[];
  dnsEnabled: boolean;
  emailSent: boolean;
  steps: AgentStep[];
  planSummary: string;
  planSource: 'live_ai' | 'walkthrough' | null;
  currentStepIndex: number;
  workers: AgentWorkerCursor[];
  proactiveSuggestions: ProactiveSuggestion[];
  efficiency: EfficiencySettings;
  runState: 'idle' | 'planning' | 'running' | 'paused_override' | 'awaiting_approval';
  errorMessage: string | null;
  onDismissError: () => void;
  starterWorkflows: StarterWorkflow[];
  safetyPolicy: SafetyPolicy;
  onRunCommand: (command: string) => void;
  onRunWorkflow: (workflow: StarterWorkflow) => void;
  onLaunchParallelTeam: () => void;
  onStopWorker: (agentId: string) => void;
  onApproveSuggestion: (suggestion: ProactiveSuggestion) => void;
  onDismissSuggestion: (suggestionId: string) => void;
  onPointerOverride: () => void;
  onResumeRun: () => void;
  onStopRun: () => void;
  onApproveStep: () => void;
  onDenyStep: () => void;
  onResetDesktop: () => void;
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

export function StudioView({
  agents,
  activeAgent,
  onChangeActiveAgent,
  mode,
  onChangeMode,
  activeWindow,
  onSelectWindow,
  files,
  terminalLines,
  dnsEnabled,
  emailSent,
  steps,
  planSummary,
  planSource,
  currentStepIndex,
  workers,
  proactiveSuggestions,
  efficiency,
  runState,
  errorMessage,
  onDismissError,
  starterWorkflows,
  safetyPolicy,
  onRunCommand,
  onRunWorkflow,
  onLaunchParallelTeam,
  onStopWorker,
  onApproveSuggestion,
  onDismissSuggestion,
  onPointerOverride,
  onResumeRun,
  onStopRun,
  onApproveStep,
  onDenyStep,
  onResetDesktop,
}: StudioViewProps) {
  const [command, setCommand] = useState('');
  const [listening, setListening] = useState(false);
  const [voiceNote, setVoiceNote] = useState<string | null>(null);
  const [screenStream, setScreenStream] = useState<MediaStream | null>(null);
  const [screenNote, setScreenNote] = useState<string | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);

  const currentStep =
    currentStepIndex >= 0 && currentStepIndex < steps.length ? steps[currentStepIndex] : null;
  const activeWorkers = workers.filter((w) => w.status === 'working' || w.status === 'typing');
  const openSuggestions = proactiveSuggestions.filter((s) => !s.dismissed);
  const savingsPct = estimateTokenSavingsPercent(
    efficiency.snapshotMode,
    efficiency.contextWindow,
  );

  const isBusy =
    runState === 'planning' ||
    runState === 'running' ||
    runState === 'paused_override' ||
    runState === 'awaiting_approval';

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = command.trim();
    if (!trimmed) return;
    onRunCommand(trimmed);
  };

  const toggleVoice = () => {
    setVoiceNote(null);
    if (listening && recognitionRef.current) {
      recognitionRef.current.stop();
      setListening(false);
      return;
    }

    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionLike;
      webkitSpeechRecognition?: new () => SpeechRecognitionLike;
    };
    const SpeechCtor = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!SpeechCtor) {
      setVoiceNote('Voice dictation is not supported in this browser. Type your instruction instead.');
      return;
    }

    const recognition = new SpeechCtor();
    recognition.lang = 'en-US';
    recognition.interimResults = false;
    recognition.onresult = (event) => {
      const transcript = event.results?.[0]?.[0]?.transcript?.trim();
      if (transcript) {
        setCommand(transcript);
        if (safetyPolicy.voiceAutoSend) {
          onRunCommand(transcript);
        }
      }
    };
    recognition.onerror = () => {
      setVoiceNote('Microphone capture stopped. Check browser microphone permissions.');
      setListening(false);
    };
    recognition.onend = () => {
      setListening(false);
    };
    recognitionRef.current = recognition;
    setListening(true);
    recognition.start();
  };

  const toggleScreenShare = async () => {
    setScreenNote(null);
    if (screenStream) {
      screenStream.getTracks().forEach((t) => t.stop());
      setScreenStream(null);
      return;
    }
    if (!navigator.mediaDevices?.getDisplayMedia) {
      setScreenNote(
        'Live screen sharing requires a desktop browser with display capture support. Use the Windows Bridge for full desktop control.',
      );
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({
        video: { frameRate: { ideal: 15, max: 30 } },
        audio: false,
      });
      stream.getVideoTracks()[0]?.addEventListener('ended', () => {
        setScreenStream(null);
      });
      setScreenStream(stream);
    } catch {
      setScreenNote('Screen share cancelled or blocked by browser permissions.');
    }
  };

  return (
    <div className="space-y-5">
      {/* Studio Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
            <span className="whitespace-nowrap">Agent</span>
            <select
              aria-label="Active agent"
              value={activeAgent.id}
              onChange={(e) => onChangeActiveAgent(e.target.value)}
              className="h-9 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 pl-3 pr-8 text-xs font-medium text-slate-900 dark:text-slate-100 focus-visible:outline-2 focus-visible:outline-[#0067C0]"
            >
              {agents.map((agent) => (
                <option key={agent.id} value={agent.id}>
                  {agent.name}
                </option>
              ))}
            </select>
          </label>

          <div
            role="group"
            aria-label="Interaction mode"
            className="inline-flex items-center p-0.5 rounded-md bg-slate-200/70 dark:bg-slate-800"
          >
            {(
              [
                ['co_work', 'Co-Work'],
                ['guide', 'Guide'],
                ['control', 'Control'],
              ] as const
            ).map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => onChangeMode(id)}
                className={`px-3 py-1.5 rounded text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                  mode === id
                    ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-sm'
                    : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onLaunchParallelTeam}
            className="inline-flex h-9 items-center gap-1.5 px-3 rounded-md bg-[#0067C0] text-white text-xs font-semibold hover:bg-[#0055A0] transition-colors whitespace-nowrap shrink-0"
          >
            <Users className="h-3.5 w-3.5" />
            Run 3 Agents
          </button>
          <button
            type="button"
            onClick={toggleScreenShare}
            className={`inline-flex h-9 items-center gap-1.5 px-3 rounded-md border text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
              screenStream
                ? 'border-[#0067C0] bg-[#0067C0]/10 text-[#0067C0] dark:text-sky-300'
                : 'border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800'
            }`}
          >
            <MonitorUp className="h-3.5 w-3.5" />
            {screenStream ? 'Stop Sharing' : 'Share Screen'}
          </button>
          <button
            type="button"
            onClick={onResetDesktop}
            className="inline-flex h-9 items-center gap-1.5 px-3 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors whitespace-nowrap shrink-0"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset
          </button>
        </div>
      </div>

      {screenNote && (
        <p className="text-xs text-amber-700 dark:text-amber-400">{screenNote}</p>
      )}

      {errorMessage && (
        <div
          role="alert"
          className="flex items-start justify-between gap-3 rounded-lg border border-rose-200 dark:border-rose-900 bg-rose-50 dark:bg-rose-950/40 px-4 py-3 text-xs text-rose-800 dark:text-rose-200"
        >
          <div className="flex items-start gap-2.5">
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{errorMessage}</span>
          </div>
          <button
            type="button"
            onClick={onDismissError}
            className="text-xs font-medium underline whitespace-nowrap"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Main Split Workspace */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className="lg:col-span-8 space-y-3 min-w-0">
          <WindowsCanvas
            mode={mode}
            activeAgent={activeAgent}
            activeWindow={activeWindow}
            onSelectWindow={onSelectWindow}
            files={files}
            terminalLines={terminalLines}
            dnsEnabled={dnsEnabled}
            emailSent={emailSent}
            currentStep={currentStep}
            workers={workers}
            runState={runState}
            safetyPolicy={safetyPolicy}
            screenStream={screenStream}
            onPointerOverride={onPointerOverride}
            onResumeRun={onResumeRun}
            onStopRun={onStopRun}
            onApproveStep={onApproveStep}
            onDenyStep={onDenyStep}
            onUserDesktopClick={onSelectWindow}
          />

          {/* Active Parallel Cursors Strip */}
          {activeWorkers.length > 0 && (
            <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
                {activeWorkers.map((w) => (
                  <div key={w.agentId} className="inline-flex items-center gap-1.5">
                    <span
                      aria-hidden="true"
                      style={{ backgroundColor: w.color }}
                      className="h-2.5 w-2.5 rounded-full shrink-0"
                    />
                    <span className="font-semibold text-slate-900 dark:text-slate-100">
                      {w.shortTag}
                    </span>
                    <span className="text-slate-500 dark:text-slate-400">
                      {w.targetApp} · {w.accountLabel}
                    </span>
                    <button
                      type="button"
                      aria-label={`Stop ${w.agentName}`}
                      onClick={() => onStopWorker(w.agentId)}
                      className="text-slate-400 hover:text-rose-600 p-0.5"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </div>
                ))}
              </div>
              <span className="text-[11px] text-slate-500 dark:text-slate-400 whitespace-nowrap">
                Your mouse & keyboard stay free
              </span>
            </div>
          )}

          {/* Command & Voice Composer */}
          <form
            onSubmit={handleSubmit}
            className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3 flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5"
          >
            <input
              type="text"
              aria-label="Desktop command instruction"
              value={command}
              onChange={(e) => setCommand(e.target.value)}
              placeholder={`Assign ${activeAgent.name} on its own cursor without hijacking yours...`}
              className="w-full sm:flex-1 min-w-0 h-10 shrink-0 px-3 rounded-md bg-slate-50 dark:bg-slate-800/70 border border-slate-200 dark:border-slate-700 text-sm text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus-visible:outline-2 focus-visible:outline-[#0067C0]"
            />
            <div className="flex items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={toggleVoice}
                aria-label={listening ? 'Stop voice dictation' : 'Start voice dictation'}
                className={`inline-flex h-10 w-10 items-center justify-center rounded-md border transition-colors ${
                  listening
                    ? 'border-rose-500 bg-rose-50 text-rose-600 dark:bg-rose-950/60 dark:text-rose-300'
                    : 'border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800'
                }`}
              >
                {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
              </button>
              {isBusy ? (
                <button
                  type="button"
                  onClick={onStopRun}
                  className="inline-flex h-10 items-center gap-1.5 px-4 rounded-md bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 text-xs font-semibold hover:opacity-90 transition-opacity whitespace-nowrap"
                >
                  <Square className="h-3.5 w-3.5" />
                  Stop
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={!command.trim()}
                  className="inline-flex h-10 items-center gap-1.5 px-4 rounded-md bg-[#0067C0] text-white text-xs font-semibold hover:bg-[#0055A0] disabled:opacity-45 disabled:cursor-not-allowed transition-colors whitespace-nowrap"
                >
                  <Send className="h-3.5 w-3.5" />
                  {mode === 'guide' ? 'Guide me' : 'Dispatch'}
                </button>
              )}
            </div>
          </form>

          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500 dark:text-slate-400 px-1 tabular-nums">
            <span>
              {PROVIDER_LABELS[activeAgent.provider]} · {efficiency.snapshotMode === 'dxgi_game' ? `DXGI ${efficiency.targetFps} FPS` : efficiency.snapshotMode === 'ui_delta' ? 'UI-tree delta' : efficiency.snapshotMode === 'active_window' ? 'Active window crop' : 'Full frame'} · {efficiency.inputTransport === 'auto_adaptive' ? 'Auto-adaptive' : efficiency.inputTransport === 'sendinput_scancode' ? 'DirectInput scancodes' : 'UIA + PostMessage'} · ~{savingsPct}% tokens saved
            </span>
            {voiceNote && <span className="text-amber-700 dark:text-amber-400">{voiceNote}</span>}
          </div>
        </div>

        {/* Right Rail: Proactive Queue + Action Steps / Walkthroughs */}
        <div className="lg:col-span-4 space-y-4">
          {openSuggestions.length > 0 && (
            <section
              aria-label="Proactive agent suggestions"
              className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden"
            >
              <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                  Proactive queue
                </h2>
                <span className="text-xs text-slate-500 dark:text-slate-400 tabular-nums">
                  {openSuggestions.length} pending
                </span>
              </div>
              <div className="divide-y divide-slate-100 dark:divide-slate-800">
                {openSuggestions.map((sug) => {
                  const agent = agents.find((a) => a.id === sug.agentId) ?? activeAgent;
                  return (
                    <div key={sug.id} className="p-3.5 space-y-2">
                      <div>
                        <p className="text-[11px] font-medium text-slate-500 dark:text-slate-400 flex items-center gap-1.5">
                          <span
                            aria-hidden="true"
                            style={{ backgroundColor: agent.cursorColor }}
                            className="h-2 w-2 rounded-full shrink-0"
                          />
                          <span>
                            {agent.shortTag} · {sug.targetApp} · {agent.accountLabel}
                          </span>
                        </p>
                        <h3 className="text-xs font-semibold text-slate-900 dark:text-slate-100 mt-0.5">
                          {sug.title}
                        </h3>
                        <p className="text-[11px] text-slate-600 dark:text-slate-300 mt-0.5 leading-snug">
                          {sug.reason}
                        </p>
                      </div>
                      <div className="flex items-center justify-end gap-2">
                        <button
                          type="button"
                          onClick={() => onDismissSuggestion(sug.id)}
                          className="px-2.5 py-1 rounded text-[11px] font-medium text-slate-500 hover:text-slate-900 dark:hover:text-white"
                        >
                          Dismiss
                        </button>
                        <button
                          type="button"
                          onClick={() => onApproveSuggestion(sug)}
                          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-[#0067C0] text-white text-[11px] font-medium hover:bg-[#0055A0] whitespace-nowrap"
                        >
                          <Play className="h-3 w-3" /> Approve & run
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          <section
            aria-label="Action plan and quick workflows"
            className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 flex flex-col overflow-hidden"
          >
            <div className="px-4 py-3 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
                {steps.length > 0 ? 'Action plan' : 'Quick walkthroughs'}
              </h2>
              {planSource && (
                <span className="text-xs text-slate-500 dark:text-slate-400">
                  {planSource === 'live_ai' ? 'Gemini live plan' : 'Local walkthrough'}
                </span>
              )}
            </div>

            {runState === 'planning' ? (
              <div className="p-4 space-y-3" aria-busy="true">
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Planning steps with {activeAgent.name}...
                </p>
                {[1, 2, 3].map((n) => (
                  <div
                    key={n}
                    className="h-12 rounded-md bg-slate-100 dark:bg-slate-800 animate-pulse"
                  />
                ))}
              </div>
            ) : steps.length > 0 ? (
              <div className="divide-y divide-slate-100 dark:divide-slate-800 max-h-[380px] overflow-y-auto">
                {planSummary && (
                  <p className="px-4 py-3 text-xs text-slate-600 dark:text-slate-300 leading-relaxed bg-slate-50/70 dark:bg-slate-800/40">
                    {planSummary}
                  </p>
                )}
                {steps.map((step, index) => {
                  const isCurrent = index === currentStepIndex;
                  return (
                    <div
                      key={step.id}
                      className={`px-4 py-3 flex items-start gap-2.5 transition-colors ${
                        isCurrent ? 'bg-[#0067C0]/6 dark:bg-[#0067C0]/15' : ''
                      }`}
                    >
                      <div className="mt-0.5 shrink-0">
                        {step.status === 'completed' ? (
                          <CheckCircle2 className="h-4 w-4 text-emerald-600 dark:text-emerald-400" />
                        ) : step.status === 'denied' ? (
                          <XCircle className="h-4 w-4 text-rose-600 dark:text-rose-400" />
                        ) : step.status === 'awaiting_approval' ? (
                          <ShieldAlert className="h-4 w-4 text-amber-600 dark:text-amber-400" />
                        ) : (
                          <Circle
                            className={`h-4 w-4 ${
                              isCurrent
                                ? 'text-[#0067C0] dark:text-sky-400'
                                : 'text-slate-300 dark:text-slate-600'
                            }`}
                          />
                        )}
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                          {index + 1}. {step.title}
                        </p>
                        <p className="text-[11px] text-slate-600 dark:text-slate-300 mt-0.5 leading-snug">
                          {step.status === 'completed' ? step.resultNote : step.instruction}
                        </p>
                        <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
                          {step.targetApp} · {getRiskLabel(step.riskCategory)}
                          {step.shortcut ? ` · ${step.shortcut}` : ''}
                        </p>
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="divide-y divide-slate-100 dark:divide-slate-800">
                {starterWorkflows.map((wf) => (
                  <div key={wf.id} className="p-3.5 flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <h3 className="text-xs font-semibold text-slate-900 dark:text-slate-100 truncate">
                        {wf.title}
                      </h3>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400 tabular-nums mt-0.5">
                        {wf.steps.length} steps · {wf.targetApp}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => onRunWorkflow(wf)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md border border-slate-200 dark:border-slate-700 text-[11px] font-medium text-slate-800 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors whitespace-nowrap shrink-0"
                    >
                      <Play className="h-3 w-3" /> Run
                    </button>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
