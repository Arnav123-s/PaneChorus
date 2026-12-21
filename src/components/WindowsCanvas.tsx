import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent } from 'react';
import {
  Check,
  FileArchive,
  FileImage,
  FileSpreadsheet,
  FileText,
  Folder,
  Globe,
  HardDrive,
  Mail,
  MousePointer2,
  Package,
  Pause,
  Play,
  Search,
  Settings as SettingsIcon,
  ShieldAlert,
  Square,
  Terminal,
} from 'lucide-react';
import type {
  AgentProfile,
  AgentStep,
  AgentWorkerCursor,
  DesktopFileItem,
  DesktopMode,
  DesktopWindowId,
  SafetyPolicy,
  TerminalLine,
} from '../types';
import { detectPointerOverride, getRiskLabel } from '../utils/agentLogic';

const WALLPAPER_URL = '/src/assets/images/windows_desktop_wallpaper_1797878785269.jpg';

interface WindowsCanvasProps {
  mode: DesktopMode;
  activeAgent: AgentProfile;
  activeWindow: DesktopWindowId;
  onSelectWindow: (win: DesktopWindowId) => void;
  files: DesktopFileItem[];
  terminalLines: TerminalLine[];
  dnsEnabled: boolean;
  emailSent: boolean;
  currentStep: AgentStep | null;
  workers: AgentWorkerCursor[];
  runState: 'idle' | 'planning' | 'running' | 'paused_override' | 'awaiting_approval';
  safetyPolicy: SafetyPolicy;
  screenStream: MediaStream | null;
  onPointerOverride: () => void;
  onResumeRun: () => void;
  onStopRun: () => void;
  onApproveStep: () => void;
  onDenyStep: () => void;
  onUserDesktopClick: (app: DesktopWindowId) => void;
}

function FileIcon({ kind }: { kind: DesktopFileItem['kind'] }) {
  switch (kind) {
    case 'folder':
      return <Folder className="h-4 w-4 text-amber-500 shrink-0" />;
    case 'xlsx':
      return <FileSpreadsheet className="h-4 w-4 text-emerald-600 shrink-0" />;
    case 'pdf':
      return <FileText className="h-4 w-4 text-rose-600 shrink-0" />;
    case 'zip':
      return <FileArchive className="h-4 w-4 text-slate-500 shrink-0" />;
    case 'installer':
      return <Package className="h-4 w-4 text-[#0067C0] shrink-0" />;
    case 'image':
    default:
      return <FileImage className="h-4 w-4 text-sky-600 shrink-0" />;
  }
}

export function WindowsCanvas({
  mode,
  activeAgent,
  activeWindow,
  onSelectWindow,
  files,
  terminalLines,
  dnsEnabled,
  emailSent,
  currentStep,
  workers,
  runState,
  safetyPolicy,
  screenStream,
  onPointerOverride,
  onResumeRun,
  onStopRun,
  onApproveStep,
  onDenyStep,
  onUserDesktopClick,
}: WindowsCanvasProps) {
  const [wallpaperFailed, setWallpaperFailed] = useState(false);
  const [userMoving, setUserMoving] = useState(false);
  const [clockText, setClockText] = useState(() =>
    new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
  );
  const lastPointerRef = useRef<{ x: number; y: number } | null>(null);
  const userMoveTimerRef = useRef<number | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const termEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const id = setInterval(() => {
      setClockText(new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }));
    }, 30000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    if (videoRef.current) {
      videoRef.current.srcObject = screenStream;
    }
  }, [screenStream]);

  useEffect(() => {
    termEndRef.current?.scrollIntoView({ block: 'nearest' });
  }, [terminalLines]);

  const handlePointerMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (mode === 'co_work' && workers.some((w) => w.status === 'working' || w.status === 'typing')) {
      setUserMoving(true);
      if (userMoveTimerRef.current) window.clearTimeout(userMoveTimerRef.current);
      userMoveTimerRef.current = window.setTimeout(() => setUserMoving(false), 1200);
      return;
    }
    if (runState !== 'running' || mode !== 'control') {
      lastPointerRef.current = null;
      return;
    }
    const prev = lastPointerRef.current;
    lastPointerRef.current = { x: e.clientX, y: e.clientY };
    if (!prev) return;
    if (
      detectPointerOverride(
        prev.x,
        prev.y,
        e.clientX,
        e.clientY,
        safetyPolicy.overrideSensitivity,
      )
    ) {
      lastPointerRef.current = null;
      onPointerOverride();
    }
  };

  const targetX = currentStep ? currentStep.x : 52;
  const targetY = currentStep ? currentStep.y : 52;
  const calloutOnLeft = targetX > 56;
  const calloutAbove = targetY > 62;

  const showOverlay =
    Boolean(currentStep) &&
    mode !== 'co_work' &&
    (runState === 'running' || runState === 'paused_override' || runState === 'awaiting_approval');

  const shortAgentLabel =
    activeAgent.name.length > 20 ? `${activeAgent.name.slice(0, 18)}...` : activeAgent.name;

  const activeWorkers = workers.filter((w) => w.status === 'working' || w.status === 'typing');

  return (
    <div
      data-testid="windows-canvas"
      data-run-state={runState}
      data-mode={mode}
      data-active-workers={activeWorkers.length}
      onPointerMove={handlePointerMove}
      className="relative w-full aspect-[16/10] sm:aspect-[16/9] min-h-[340px] rounded-xl overflow-hidden border border-slate-200 dark:border-slate-800 bg-slate-200 dark:bg-slate-950 select-none"
    >
      {/* Background: Live shared Windows screen OR generated Windows 11 wallpaper */}
      {screenStream ? (
        <video
          ref={videoRef}
          autoPlay
          playsInline
          muted
          className="absolute inset-0 h-full w-full object-contain bg-slate-950"
        />
      ) : (
        <>
          {!wallpaperFailed ? (
            <img
              src={WALLPAPER_URL}
              alt="Windows desktop background"
              referrerPolicy="no-referrer"
              onError={() => setWallpaperFailed(true)}
              className="absolute inset-0 h-full w-full object-cover"
            />
          ) : (
            <div
              aria-hidden="true"
              className="absolute inset-0 bg-gradient-to-br from-slate-200 via-sky-100 to-blue-300 dark:from-slate-900 dark:via-slate-800 dark:to-sky-950"
            />
          )}

          {/* Subtle Desktop Icons column */}
          <div className="hidden sm:flex flex-col gap-3 absolute left-3 top-3 z-10 text-slate-900">
            <button
              type="button"
              onClick={() => onUserDesktopClick('explorer')}
              className="flex flex-col items-center gap-1 w-14 py-1.5 rounded hover:bg-white/40 transition-colors"
            >
              <HardDrive className="h-5 w-5 text-[#0067C0]" />
              <span className="text-[10px] font-medium leading-tight text-center drop-shadow-sm">
                This PC
              </span>
            </button>
            <button
              type="button"
              onClick={() => onUserDesktopClick('powershell')}
              className="flex flex-col items-center gap-1 w-14 py-1.5 rounded hover:bg-white/40 transition-colors"
            >
              <Terminal className="h-5 w-5 text-slate-800" />
              <span className="text-[10px] font-medium leading-tight text-center drop-shadow-sm">
                Terminal
              </span>
            </button>
          </div>

          {/* File Explorer Window */}
          <div
            onClick={() => onSelectWindow('explorer')}
            className={`absolute top-[7%] sm:top-[8%] h-[73%] sm:h-[71%] rounded-lg overflow-hidden border transition-shadow ${
              activeWindow === 'explorer'
                ? 'flex z-20 shadow-xl border-slate-300/90 dark:border-slate-600'
                : 'hidden sm:flex z-10 shadow-md border-slate-300/60 dark:border-slate-700'
            } left-[4%] w-[92%] sm:left-[9.5%] sm:w-[46.5%] bg-white/95 dark:bg-slate-900/95 backdrop-blur-md flex-col`}
          >
            <div className="flex items-center justify-between px-3 py-1.5 border-b border-slate-200 dark:border-slate-800 bg-slate-50/90 dark:bg-slate-800/90">
              <div className="flex items-center gap-2 min-w-0">
                <Folder className="h-3.5 w-3.5 text-amber-500 shrink-0" />
                <span className="text-xs font-medium text-slate-800 dark:text-slate-100 truncate">
                  Downloads — File Explorer
                </span>
              </div>
              <div className="flex items-center gap-2 text-[10px] text-slate-500 font-mono">
                <span aria-hidden="true">—</span>
                <span aria-hidden="true">□</span>
                <span aria-hidden="true">×</span>
              </div>
            </div>

            <div className="flex items-center justify-between gap-2 px-3 py-1.5 border-b border-slate-200/80 dark:border-slate-800 text-[11px] text-slate-600 dark:text-slate-300">
              <span className="truncate font-mono text-[10px] text-slate-500 dark:text-slate-400">
                C:\Users\Admin\Downloads
              </span>
              <span className="hidden md:inline-flex items-center gap-1 text-[10px] text-slate-500 shrink-0">
                <Search className="h-3 w-3" /> Search
              </span>
            </div>

            <div className="flex-1 overflow-y-auto px-2 py-1.5 divide-y divide-slate-100 dark:divide-slate-800/80">
              {files.map((file) => (
                <div
                  key={file.id}
                  className="flex items-center justify-between gap-2 px-2 py-1.5 rounded hover:bg-slate-100 dark:hover:bg-slate-800/70 text-xs"
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <FileIcon kind={file.kind} />
                    <span className="truncate text-slate-800 dark:text-slate-100 font-medium">
                      {file.name}
                    </span>
                  </div>
                  <span className="text-[11px] font-mono tabular-nums text-slate-500 dark:text-slate-400 shrink-0">
                    {file.size}
                  </span>
                </div>
              ))}
            </div>
          </div>

          {/* PowerShell Window */}
          <div
            onClick={() => onSelectWindow('powershell')}
            className={`absolute top-[7%] sm:top-[10%] h-[73%] sm:h-[69%] rounded-lg overflow-hidden border transition-shadow ${
              activeWindow === 'powershell'
                ? 'flex z-20 shadow-xl border-slate-600'
                : 'hidden sm:flex z-10 shadow-md border-slate-700/70'
            } left-[4%] w-[92%] sm:left-auto sm:right-[3%] sm:w-[39%] bg-[#0C1524]/95 text-slate-100 backdrop-blur-md flex-col`}
          >
            <div className="flex items-center justify-between px-3 py-1.5 border-b border-slate-800 bg-[#080F1A]">
              <div className="flex items-center gap-2 min-w-0">
                <Terminal className="h-3.5 w-3.5 text-sky-400 shrink-0" />
                <span className="text-xs font-medium text-slate-200 truncate">
                  Windows PowerShell
                </span>
              </div>
              <span className="text-[10px] font-mono text-slate-400">pwsh</span>
            </div>
            <div className="flex-1 overflow-y-auto px-3 py-2 font-mono text-[10px] sm:text-[11px] leading-relaxed space-y-1">
              {terminalLines.map((line) => (
                <p
                  key={line.id}
                  className={`break-words ${
                    line.kind === 'prompt'
                      ? 'text-sky-300'
                      : line.kind === 'success'
                        ? 'text-emerald-300'
                        : line.kind === 'warning'
                          ? 'text-amber-300'
                          : 'text-slate-300'
                  }`}
                >
                  {line.text}
                </p>
              ))}
              <div ref={termEndRef} />
            </div>
          </div>

          {/* Windows Settings Window (elevated when focused) */}
          {activeWindow === 'settings' && (
            <div className="absolute left-[18%] top-[12%] w-[64%] h-[66%] z-30 rounded-lg overflow-hidden border border-slate-300 dark:border-slate-700 shadow-2xl bg-white/95 dark:bg-slate-900/95 backdrop-blur-md flex flex-col">
              <div className="flex items-center justify-between px-3 py-2 border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800">
                <div className="flex items-center gap-2">
                  <SettingsIcon className="h-3.5 w-3.5 text-[#0067C0]" />
                  <span className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                    Windows Settings — Update & Network
                  </span>
                </div>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onSelectWindow('explorer');
                  }}
                  aria-label="Close Settings window"
                  className="text-xs text-slate-500 hover:text-slate-900 dark:hover:text-white px-1"
                >
                  ×
                </button>
              </div>
              <div className="p-4 space-y-3 text-xs flex-1 overflow-y-auto">
                <div className="flex items-center justify-between gap-3 py-2 border-b border-slate-200 dark:border-slate-800">
                  <div>
                    <p className="font-semibold text-slate-900 dark:text-slate-100">
                      Windows Update
                    </p>
                    <p className="text-slate-500 dark:text-slate-400">
                      1 security intelligence update ready for review
                    </p>
                  </div>
                  <span className="text-[11px] font-medium text-[#0067C0] whitespace-nowrap">
                    Check updates
                  </span>
                </div>
                <div className="flex items-center justify-between gap-3 py-2 border-b border-slate-200 dark:border-slate-800">
                  <div>
                    <p className="font-semibold text-slate-900 dark:text-slate-100">
                      Encrypted DNS-over-HTTPS
                    </p>
                    <p className="text-slate-500 dark:text-slate-400">
                      Protect Windows adapter lookups over HTTPS
                    </p>
                  </div>
                  <span
                    className={`text-[11px] font-medium whitespace-nowrap ${
                      dnsEnabled ? 'text-emerald-700 dark:text-emerald-400' : 'text-slate-500'
                    }`}
                  >
                    {dnsEnabled ? 'Enabled' : 'Off'}
                  </span>
                </div>
              </div>
            </div>
          )}

          {/* Browser / Mail Window (elevated when focused) */}
          {activeWindow === 'browser' && (
            <div className="absolute left-[14%] top-[10%] w-[72%] h-[70%] z-30 rounded-lg overflow-hidden border border-slate-300 dark:border-slate-700 shadow-2xl bg-white/95 dark:bg-slate-900/95 backdrop-blur-md flex flex-col">
              <div className="flex items-center justify-between px-3 py-2 border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800">
                <div className="flex items-center gap-2 min-w-0">
                  <Mail className="h-3.5 w-3.5 text-[#0067C0] shrink-0" />
                  <span className="text-xs font-semibold text-slate-900 dark:text-slate-100 truncate">
                    Mail — Q4 Budget Draft
                  </span>
                </div>
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onSelectWindow('explorer');
                  }}
                  aria-label="Close Browser window"
                  className="text-xs text-slate-500 hover:text-slate-900 dark:hover:text-white px-1"
                >
                  ×
                </button>
              </div>
              <div className="p-4 flex-1 flex flex-col justify-between text-xs gap-3">
                <div className="space-y-2">
                  <div className="flex gap-2 pb-1.5 border-b border-slate-200 dark:border-slate-800">
                    <span className="text-slate-500 w-14">To</span>
                    <span className="text-slate-900 dark:text-slate-100 font-mono">
                      finance-team@company.example
                    </span>
                  </div>
                  <div className="flex gap-2 pb-1.5 border-b border-slate-200 dark:border-slate-800">
                    <span className="text-slate-500 w-14">Subject</span>
                    <span className="text-slate-900 dark:text-slate-100 font-medium">
                      Q4 Budget Review & Proposal Attachment
                    </span>
                  </div>
                  <p className="text-slate-600 dark:text-slate-300 leading-relaxed pt-1">
                    Attached is Q4_Budget_Draft.xlsx along with the latest proposal for review before Friday sign-off.
                  </p>
                </div>
                <div className="flex items-center justify-between pt-2 border-t border-slate-200 dark:border-slate-800">
                  <span className="text-[11px] font-mono text-slate-500">
                    Q4_Budget_Draft.xlsx (482 KB)
                  </span>
                  <span
                    className={`inline-flex items-center gap-1 px-3 py-1 rounded text-[11px] font-semibold ${
                      emailSent
                        ? 'bg-emerald-600 text-white'
                        : 'bg-[#0067C0] text-white'
                    }`}
                  >
                    {emailSent ? (
                      <>
                        <Check className="h-3 w-3" /> Sent
                      </>
                    ) : (
                      'Send'
                    )}
                  </span>
                </div>
              </div>
            </div>
          )}

          {/* Windows 11 Frosted Taskbar */}
          <div className="absolute inset-x-0 bottom-0 h-10 z-30 bg-white/85 dark:bg-slate-900/85 backdrop-blur-md border-t border-slate-200/80 dark:border-slate-800 flex items-center justify-between px-4">
            <div className="w-28 hidden sm:block text-[10px] text-slate-600 dark:text-slate-300 font-medium truncate">
              {userMoving ? 'Your cursor free' : 'Win 11 · Co-Work'}
            </div>
            <div className="flex items-center gap-1.5 mx-auto">
              {[
                { id: 'explorer' as const, label: 'Explorer', icon: Folder },
                { id: 'powershell' as const, label: 'PowerShell', icon: Terminal },
                { id: 'browser' as const, label: 'Mail & Web', icon: Globe },
                { id: 'settings' as const, label: 'Settings', icon: SettingsIcon },
              ].map((item) => {
                const Icon = item.icon;
                const active = activeWindow === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    aria-label={`Focus ${item.label}`}
                    onClick={() => onSelectWindow(item.id)}
                    className={`relative h-8 w-9 rounded flex items-center justify-center transition-colors ${
                      active
                        ? 'bg-[#0067C0]/12 text-[#0067C0] dark:bg-sky-500/20 dark:text-sky-300'
                        : 'text-slate-700 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-slate-800'
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                    {active && (
                      <span
                        aria-hidden="true"
                        className="absolute bottom-0.5 h-0.5 w-4 rounded-full bg-[#0067C0] dark:bg-sky-400"
                      />
                    )}
                  </button>
                );
              })}
            </div>
            <div className="w-20 text-right text-[11px] font-mono tabular-nums text-slate-700 dark:text-slate-200">
              {clockText}
            </div>
          </div>
        </>
      )}

      {/* Non-hijacking Multi-Cursor & Virtual Keyboard Layer */}
      {activeWorkers.length > 0 && (
        <div
          className="pointer-events-none absolute inset-0 z-40"
          data-testid="multi-cursor-layer"
          aria-live="polite"
        >
          {activeWorkers.map((worker) => {
            const flipLeft = worker.x > 55;
            const flipUp = worker.y > 74;
            return (
              <div
                key={worker.agentId}
                data-testid={`agent-cursor-${worker.agentId}`}
                style={{
                  transform: `translate(${worker.x}%, ${worker.y}%)`,
                }}
                className="agent-cursor-glide absolute inset-0"
              >
                <div className="relative -translate-x-1 -translate-y-1 inline-flex flex-col items-start">
                  <MousePointer2
                    style={{ color: worker.color, fill: worker.color }}
                    className="h-5 w-5 drop-shadow-md"
                  />
                  <div
                    style={{ backgroundColor: worker.color }}
                    className={`absolute inline-flex flex-col rounded px-2 py-0.5 text-[10px] leading-tight text-white shadow-lg whitespace-nowrap max-w-[140px] sm:max-w-[170px] ${
                      flipLeft ? 'right-1 -translate-x-1' : 'left-4'
                    } ${flipUp ? 'bottom-5' : 'top-4'}`}
                  >
                    <span className="font-semibold truncate">
                      {worker.shortTag} · {worker.accountLabel}
                    </span>
                    {worker.activeKeyPreview && (
                      <span className="font-mono text-[9px] opacity-90 truncate">
                        ⌨ {worker.activeKeyPreview}
                      </span>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Guide Mode: Highlight Ring + Step Callout */}
      {showOverlay && mode === 'guide' && currentStep && (
        <div
          className="pointer-events-none absolute inset-0 z-40"
          aria-live="polite"
        >
          <div
            style={{
              left: `${targetX}%`,
              top: `${targetY}%`,
              transform: 'translate(-50%, -50%)',
            }}
            className="absolute h-12 w-12 rounded-full border-2 border-[#0067C0] bg-[#0067C0]/12 shadow-lg transition-all duration-500"
          />
          <div
            style={{
              left: `${targetX}%`,
              top: `${targetY}%`,
              transform: `translate(${calloutOnLeft ? 'calc(-100% - 28px)' : '28px'}, ${calloutAbove ? 'calc(-100% - 14px)' : '-50%'})`,
            }}
            className="absolute w-56 sm:w-64 rounded-lg border border-[#0067C0]/40 bg-white dark:bg-slate-900 p-3 shadow-xl transition-all duration-500"
          >
            <p className="text-[11px] font-semibold text-[#0067C0] dark:text-sky-300">
              Guide step
            </p>
            <p className="text-xs font-semibold text-slate-900 dark:text-slate-100 mt-0.5">
              {currentStep.title}
            </p>
            <p className="text-[11px] text-slate-600 dark:text-slate-300 mt-1 leading-snug">
              {currentStep.instruction}
            </p>
            {currentStep.shortcut && (
              <p className="text-[10px] font-mono text-slate-500 dark:text-slate-400 mt-1.5">
                Shortcut: {currentStep.shortcut}
              </p>
            )}
          </div>
        </div>
      )}

      {/* Control Mode: Single Dedicated Agent Cursor */}
      {showOverlay && mode === 'control' && currentStep && (
        <div
          className="pointer-events-none absolute inset-0 z-40"
          aria-live="polite"
        >
          <div
            style={{
              transform: `translate(${targetX}%, ${targetY}%)`,
            }}
            className="agent-cursor-glide absolute inset-0"
          >
            <div className="relative -translate-x-1 -translate-y-1">
              <MousePointer2 className="h-6 w-6 text-[#0067C0] fill-[#0067C0] drop-shadow-md" />
              <div className="ml-4 -mt-1 inline-flex items-center gap-1.5 rounded bg-[#0067C0] px-2 py-0.5 text-[10px] font-medium text-white shadow-md whitespace-nowrap">
                <span>{shortAgentLabel}</span>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Human Override Pause Banner (Control Mode only) */}
      {runState === 'paused_override' && (
        <div
          role="status"
          className="absolute inset-x-4 top-4 z-50 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-300 dark:border-amber-700 bg-white dark:bg-slate-900 px-4 py-3 shadow-lg"
        >
          <div className="flex items-center gap-2.5 min-w-0">
            <Pause className="h-4 w-4 text-amber-600 dark:text-amber-400 shrink-0" />
            <div className="min-w-0">
              <p className="text-xs font-semibold text-slate-900 dark:text-slate-100">
                Paused for your pointer
              </p>
              <p className="text-[11px] text-slate-600 dark:text-slate-300">
                Mouse movement yielded control back to you automatically.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={onResumeRun}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-[#0067C0] text-white text-xs font-medium hover:bg-[#0055A0] transition-colors whitespace-nowrap"
            >
              <Play className="h-3.5 w-3.5" /> Resume
            </button>
            <button
              type="button"
              onClick={onStopRun}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-200 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors whitespace-nowrap"
            >
              <Square className="h-3 w-3" /> Stop
            </button>
          </div>
        </div>
      )}

      {/* Sensitive Action Approval Overlay */}
      {runState === 'awaiting_approval' && currentStep && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="approval-title"
          className="absolute inset-0 z-50 flex items-center justify-center bg-slate-950/40 p-4 backdrop-blur-[2px]"
        >
          <div className="w-full max-w-md rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 p-5 shadow-2xl">
            <div className="flex items-start gap-3">
              <ShieldAlert className="h-5 w-5 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
              <div className="min-w-0">
                <p className="text-xs font-medium text-amber-700 dark:text-amber-400">
                  Confirmation required · {getRiskLabel(currentStep.riskCategory)}
                </p>
                <h3
                  id="approval-title"
                  className="text-sm font-semibold text-slate-900 dark:text-slate-100 mt-1"
                >
                  {currentStep.title}
                </h3>
                <p className="text-xs text-slate-600 dark:text-slate-300 mt-1.5 leading-relaxed">
                  {currentStep.instruction}
                </p>
                {currentStep.typedText && (
                  <pre className="mt-2.5 rounded-md bg-slate-100 dark:bg-slate-800 px-3 py-2 text-[11px] font-mono text-slate-800 dark:text-slate-200 overflow-x-auto">
                    {currentStep.typedText}
                  </pre>
                )}
              </div>
            </div>

            <div className="mt-5 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={onDenyStep}
                className="px-3.5 py-2 rounded-md border border-slate-300 dark:border-slate-700 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors whitespace-nowrap"
              >
                Deny action
              </button>
              <button
                type="button"
                onClick={onApproveStep}
                className="px-3.5 py-2 rounded-md bg-[#0067C0] text-xs font-medium text-white hover:bg-[#0055A0] transition-colors whitespace-nowrap"
              >
                Approve step
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
