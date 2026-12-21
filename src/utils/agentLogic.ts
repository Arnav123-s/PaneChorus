import type {
  AgentActionType,
  AgentProfile,
  AgentProvider,
  AgentStep,
  DesktopWindowId,
  EfficiencySettings,
  RiskCategory,
  RoutingConfig,
  SafetyPolicy,
  SessionRecord,
  SessionStatus,
  SnapshotMode,
} from '../types';

export interface AgentFormInput {
  name: string;
  provider: AgentProvider;
  model: string;
  endpoint: string;
  subscriptionLabel: string;
  authMode: AgentProfile['authMode'];
  envVarName?: string;
}

export interface ValidationResult {
  valid: boolean;
  errors: Record<string, string>;
}

const VALID_PROTOCOLS = ['http://', 'https://', 'cli://', 'mcp://', '/api/'];

export function validateAgentConfig(input: AgentFormInput): ValidationResult {
  const errors: Record<string, string> = {};

  if (!input.name.trim()) {
    errors.name = 'Enter a display name for this agent.';
  } else if (input.name.trim().length > 48) {
    errors.name = 'Keep the name under 48 characters.';
  }

  if (!input.model.trim()) {
    errors.model = 'Enter a model or CLI target name.';
  }

  const endpoint = input.endpoint.trim();
  if (!endpoint) {
    errors.endpoint = 'Provide an endpoint URL or CLI bridge URI.';
  } else if (!VALID_PROTOCOLS.some((p) => endpoint.startsWith(p))) {
    errors.endpoint = 'Use http://, https://, cli://, mcp://, or /api/.';
  }

  if (input.authMode === 'env_token' && input.envVarName && !/^[A-Z0-9_]+$/.test(input.envVarName.trim())) {
    errors.envVarName = 'Use uppercase letters, digits, and underscores only.';
  }

  return {
    valid: Object.keys(errors).length === 0,
    errors,
  };
}

export function filterAgents(
  agents: AgentProfile[],
  query: string,
  category: 'all' | 'subscription' | 'local' | 'builtin',
): AgentProfile[] {
  const q = query.trim().toLowerCase();

  return agents.filter((agent) => {
    const matchesCategory =
      category === 'all' ||
      (category === 'builtin' && agent.provider === 'gemini_builtin') ||
      (category === 'local' &&
        (agent.provider === 'local_ollama' || agent.authMode === 'none')) ||
      (category === 'subscription' &&
        (agent.provider === 'openai_sub' ||
          agent.provider === 'anthropic_sub' ||
          agent.provider === 'ide_bridge' ||
          agent.provider === 'custom_mcp'));

    if (!matchesCategory) return false;
    if (!q) return true;

    return (
      agent.name.toLowerCase().includes(q) ||
      agent.model.toLowerCase().includes(q) ||
      agent.subscriptionLabel.toLowerCase().includes(q) ||
      agent.endpoint.toLowerCase().includes(q) ||
      agent.notes.toLowerCase().includes(q)
    );
  });
}

export function filterSessions(
  sessions: SessionRecord[],
  query: string,
  status: 'all' | SessionStatus,
): SessionRecord[] {
  const q = query.trim().toLowerCase();
  return sessions.filter((session) => {
    if (status !== 'all' && session.status !== status) {
      return false;
    }
    if (!q) return true;
    return (
      session.command.toLowerCase().includes(q) ||
      session.agentName.toLowerCase().includes(q) ||
      session.providerLabel.toLowerCase().includes(q)
    );
  });
}

export function shouldRequireApproval(
  risk: RiskCategory,
  policy: SafetyPolicy,
): boolean {
  switch (risk) {
    case 'file_delete':
      return policy.confirmFileDelete;
    case 'admin_shell':
      return policy.confirmAdminShell;
    case 'external_message':
      return policy.confirmExternalMessage;
    case 'system_config':
      return policy.confirmSystemConfig;
    case 'none':
    default:
      return false;
  }
}

export function getRiskLabel(risk: RiskCategory): string {
  switch (risk) {
    case 'file_delete':
      return 'File deletion';
    case 'admin_shell':
      return 'Elevated command';
    case 'external_message':
      return 'External message';
    case 'system_config':
      return 'System setting';
    case 'none':
    default:
      return 'Safe action';
  }
}

export function getOverrideThresholdPx(sensitivity: SafetyPolicy['overrideSensitivity']): number {
  switch (sensitivity) {
    case 'high':
      return 14;
    case 'low':
      return 56;
    case 'medium':
    default:
      return 28;
  }
}

export function detectPointerOverride(
  prevX: number,
  prevY: number,
  nextX: number,
  nextY: number,
  sensitivity: SafetyPolicy['overrideSensitivity'],
): boolean {
  const dx = nextX - prevX;
  const dy = nextY - prevY;
  const distance = Math.hypot(dx, dy);
  return distance >= getOverrideThresholdPx(sensitivity);
}

const ALLOWED_APPS: DesktopWindowId[] = [
  'explorer',
  'powershell',
  'browser',
  'settings',
  'desktop',
];
const ALLOWED_ACTIONS: AgentActionType[] = [
  'click',
  'double_click',
  'type',
  'shortcut',
  'command',
  'inspect',
];
const ALLOWED_RISKS: RiskCategory[] = [
  'none',
  'file_delete',
  'admin_shell',
  'external_message',
  'system_config',
];

function clamp(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) return (min + max) / 2;
  return Math.min(max, Math.max(min, Math.round(value)));
}

export function parseAgentPlanResponse(payload: unknown): {
  summary: string;
  steps: AgentStep[];
} | null {
  if (!payload || typeof payload !== 'object') {
    return null;
  }
  const obj = payload as { summary?: unknown; steps?: unknown };
  if (!Array.isArray(obj.steps) || obj.steps.length === 0) {
    return null;
  }

  const normalizedSteps: AgentStep[] = [];
  for (let i = 0; i < obj.steps.length; i += 1) {
    const raw = obj.steps[i];
    if (!raw || typeof raw !== 'object') continue;
    const item = raw as Record<string, unknown>;
    const title = typeof item.title === 'string' && item.title.trim() ? item.title.trim() : `Step ${i + 1}`;
    const instruction =
      typeof item.instruction === 'string' && item.instruction.trim()
        ? item.instruction.trim()
        : title;
    const targetApp = ALLOWED_APPS.includes(item.targetApp as DesktopWindowId)
      ? (item.targetApp as DesktopWindowId)
      : 'explorer';
    const actionType = ALLOWED_ACTIONS.includes(item.actionType as AgentActionType)
      ? (item.actionType as AgentActionType)
      : 'click';
    const riskCategory = ALLOWED_RISKS.includes(item.riskCategory as RiskCategory)
      ? (item.riskCategory as RiskCategory)
      : 'none';
    const resultNote =
      typeof item.resultNote === 'string' && item.resultNote.trim()
        ? item.resultNote.trim()
        : 'Step completed.';

    normalizedSteps.push({
      id: `step-${Date.now()}-${i}`,
      title,
      instruction,
      targetApp,
      actionType,
      x: clamp(Number(item.x), 8, 92),
      y: clamp(Number(item.y), 10, 94),
      typedText: typeof item.typedText === 'string' ? item.typedText : undefined,
      shortcut: typeof item.shortcut === 'string' ? item.shortcut : undefined,
      riskCategory,
      resultNote,
      status: 'pending',
    });
  }

  if (normalizedSteps.length === 0) {
    return null;
  }

  return {
    summary:
      typeof obj.summary === 'string' && obj.summary.trim()
        ? obj.summary.trim()
        : 'Windows desktop action plan ready.',
    steps: normalizedSteps,
  };
}

export function estimateTokenSavingsPercent(
  snapshotMode: SnapshotMode,
  contextWindow: EfficiencySettings['contextWindow'],
): number {
  const base =
    snapshotMode === 'ui_delta'
      ? 84
      : snapshotMode === 'dxgi_game'
        ? 72
        : snapshotMode === 'active_window'
          ? 58
          : 10;
  const bonus = contextWindow === 'compact' ? 6 : 0;
  return Math.min(95, base + bonus);
}

export function describeCaptureProfile(efficiency: EfficiencySettings): string {
  switch (efficiency.snapshotMode) {
    case 'dxgi_game':
      return `DXGI ${efficiency.targetFps} FPS`;
    case 'active_window':
      return 'Active window crop';
    case 'full_frame':
      return 'Full frame';
    case 'ui_delta':
    default:
      return 'UI-tree delta';
  }
}

export function shouldSkipProbe(
  agent: AgentProfile,
  efficiency: EfficiencySettings,
  nowMs: number = Date.now(),
): boolean {
  if (!efficiency.skipRepeatProbes) return false;
  if (!agent.lastCheckedAt || agent.lastStatus === 'error' || agent.lastStatus === 'offline') {
    return false;
  }
  const checkedMs = Date.parse(agent.lastCheckedAt);
  if (!Number.isFinite(checkedMs)) return false;
  return nowMs - checkedMs < efficiency.cacheTtlMinutes * 60 * 1000;
}

export function createWorkerStepsForApp(
  targetApp: DesktopWindowId,
  title: string,
  riskCategory: RiskCategory = 'none',
): AgentStep[] {
  const idPrefix = `w-${Date.now()}-${Math.floor(Math.random() * 1000)}`;
  switch (targetApp) {
    case 'powershell':
      return [
        {
          id: `${idPrefix}-1`,
          title: 'Focus virtual PowerShell handle',
          instruction: 'Attach background input stream without moving user mouse.',
          targetApp: 'powershell',
          actionType: 'click',
          x: 72,
          y: 34,
          riskCategory: 'none',
          resultNote: 'Attached to PowerShell handle.',
          status: 'pending',
        },
        {
          id: `${idPrefix}-2`,
          title,
          instruction: 'Stream command via virtual keyboard channel.',
          targetApp: 'powershell',
          actionType: 'command',
          x: 75,
          y: 52,
          typedText: 'Get-ChildItem $env:TEMP -Recurse | Measure-Object Length -Sum',
          riskCategory,
          resultNote: 'Completed PowerShell task (1,248 MB found).',
          status: 'pending',
        },
      ];
    case 'browser':
      return [
        {
          id: `${idPrefix}-1`,
          title: 'Read Mail window UI tree',
          instruction: 'Check recipient and attachment via delta snapshot.',
          targetApp: 'browser',
          actionType: 'inspect',
          x: 52,
          y: 38,
          riskCategory: 'none',
          resultNote: 'Verified draft recipient and attachment.',
          status: 'pending',
        },
        {
          id: `${idPrefix}-2`,
          title,
          instruction: 'Prepare draft action in background browser tab.',
          targetApp: 'browser',
          actionType: 'click',
          x: 68,
          y: 66,
          riskCategory,
          resultNote: 'Mail task completed under permission.',
          status: 'pending',
        },
      ];
    case 'settings':
      return [
        {
          id: `${idPrefix}-1`,
          title: 'Inspect Windows Update status',
          instruction: 'Read pending patches without stealing active window focus.',
          targetApp: 'settings',
          actionType: 'inspect',
          x: 52,
          y: 36,
          riskCategory: 'none',
          resultNote: '1 security intelligence update available.',
          status: 'pending',
        },
        {
          id: `${idPrefix}-2`,
          title,
          instruction: 'Review network & update configuration.',
          targetApp: 'settings',
          actionType: 'click',
          x: 58,
          y: 56,
          riskCategory,
          resultNote: 'Settings check completed.',
          status: 'pending',
        },
      ];
    case 'explorer':
    default:
      return [
        {
          id: `${idPrefix}-1`,
          title: 'Read Explorer UI-tree delta',
          instruction: 'Locate loose files in Downloads without moving your pointer.',
          targetApp: 'explorer',
          actionType: 'inspect',
          x: 28,
          y: 36,
          riskCategory: 'none',
          resultNote: 'Scanned 6 items in Downloads.',
          status: 'pending',
        },
        {
          id: `${idPrefix}-2`,
          title,
          instruction: 'Execute Explorer folder action via virtual keyboard.',
          targetApp: 'explorer',
          actionType: 'shortcut',
          x: 32,
          y: 52,
          shortcut: 'Ctrl+Shift+N',
          typedText: 'Finance',
          riskCategory,
          resultNote: 'Organized Finance folder in background.',
          status: 'pending',
        },
      ];
  }
}

export function generateWindowsConfigJson(
  agents: AgentProfile[],
  activeAgentId: string,
  safety: SafetyPolicy,
  routing: RoutingConfig,
  efficiency?: EfficiencySettings,
): string {
  const config = {
    schema: 'panechorus.windows.multiseat.v3',
    referenceArchitecture: 'noca-inspired-dxgi-uia-hybrid',
    bridge: {
      host: '127.0.0.1',
      port: 4782,
      inputMode: efficiency?.inputTransport ?? 'auto_adaptive',
      cursorOverlay: 'win32-layered-clickthrough-per-agent',
      captureBackend: efficiency?.snapshotMode ?? 'ui_delta',
      targetFps: efficiency?.targetFps ?? 60,
      adaptiveOptimization: efficiency?.adaptiveOptimization ?? true,
      adaptiveHintsFile: 'adaptive_hints.json',
      skipRepeatProbes: efficiency?.skipRepeatProbes ?? true,
      cacheTtlMinutes: efficiency?.cacheTtlMinutes ?? 60,
      keepSessionsWarm: efficiency?.keepSessionsWarm ?? true,
    },
    activeAgentId,
    routing,
    groupChat: {
      allowAgentCrossTalk: efficiency?.allowAgentCrossTalk ?? true,
      maxAutoTurns: efficiency?.maxGroupAutoTurns ?? 2,
      contextWindow: efficiency?.contextWindow ?? 'compact',
    },
    safetyPolicy: {
      confirmFileDelete: safety.confirmFileDelete,
      confirmAdminShell: safety.confirmAdminShell,
      confirmExternalMessage: safety.confirmExternalMessage,
      confirmSystemConfig: safety.confirmSystemConfig,
      overrideSensitivityPx: getOverrideThresholdPx(safety.overrideSensitivity),
      defaultMode: safety.defaultMode,
      voiceAutoSend: safety.voiceAutoSend,
    },
    providers: agents.map((agent) => ({
      id: agent.id,
      name: agent.name,
      shortTag: agent.shortTag,
      accountLabel: agent.accountLabel,
      cursorColor: agent.cursorColor,
      provider: agent.provider,
      model: agent.model,
      endpoint: agent.endpoint,
      authMode: agent.authMode,
      envVarName: agent.envVarName ?? null,
      permissions: agent.permissions,
      capabilities: {
        vision: agent.supportsVision,
        directControl: agent.supportsDirectControl,
        voice: agent.supportsVoice,
      },
    })),
  };

  return JSON.stringify(config, null, 2);
}

export function generatePowerShellBridge(activeAgent: AgentProfile): string {
  return `# PaneChorus Multi-Seat & Low-Latency Bridge for Windows 10 (19041+) & Windows 11
# Architecture inspired by NVIDIA NOCA & open-source Windows desktop runners:
#   - Non-hijacking virtual cursors + background input (UIA + PostMessage)
#   - High-FPS DXGI Desktop Duplication ring buffer (dxcam) for complex games & live UI
#   - Hardware DirectInput scancodes (SendInput) when a game requires low-level keys

$ErrorActionPreference = "Stop"
$BridgeDir = Join-Path $env:USERPROFILE ".panechorus"
$ConfigPath = Join-Path $BridgeDir "agent-config.json"

New-Item -ItemType Directory -Force -Path $BridgeDir | Out-Null

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
  throw "Python 3.11+ is required. Install with: winget install Python.Python.3.12"
}

if (-not (Test-Path $ConfigPath)) {
  Write-Warning "Copy downloaded agent-config.json into $ConfigPath first."
}

$VenvPath = Join-Path $BridgeDir "venv"
if (-not (Test-Path $VenvPath)) {
  python -m venv $VenvPath
}

& (Join-Path $VenvPath "Scripts\\pip.exe") install --quiet --upgrade pywinauto pywin32 uiautomation aiohttp dxcam numpy

Write-Host "Default coordinator: ${activeAgent.name} (${activeAgent.model})" -ForegroundColor Green
Write-Host "Hybrid UIA + DXGI/DirectInput bridge listening on http://127.0.0.1:4782" -ForegroundColor Cyan
& (Join-Path $VenvPath "Scripts\\python.exe") (Join-Path $BridgeDir "panechorus-agent.py") --config $ConfigPath
`;
}

export function generatePythonRunner(
  activeAgent: AgentProfile,
  safety: SafetyPolicy,
  efficiency?: EfficiencySettings,
): string {
  const snapshotMode = efficiency?.snapshotMode ?? 'ui_delta';
  const inputTransport = efficiency?.inputTransport ?? 'auto_adaptive';
  const targetFps = efficiency?.targetFps ?? 60;
  const adaptiveEnabled = efficiency?.adaptiveOptimization ?? true;
  const cacheTtl = efficiency?.cacheTtlMinutes ?? 60;
  const thresholdPx = getOverrideThresholdPx(safety.overrideSensitivity);
  return `"""
PaneChorus Multi-Agent Hybrid Runner (Windows 10/11)
Inspired by NVIDIA NOCA parallel desktop control + DXGI/DirectInput game loops:
- Productivity mode: Non-hijacking click-through cursors + Win32 PostMessage / UIA
  so every model/subscription works simultaneously without stealing your mouse.
- Fast game mode: Async DXGI Desktop Duplication ring buffer (dxcam, ${targetFps} FPS)
  paired with Win32 SendInput hardware DirectInput scancodes for DirectX/Vulkan games.
- Adaptive self-tuning: AdaptiveHintStore persists per-app UI anchors, capture mode,
  and observed latency in adaptive_hints.json so models improve speed over time.
"""

import argparse
import asyncio
import ctypes
from ctypes import wintypes
import json
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, Optional

import win32api
import win32con
import win32gui

try:
    import dxcam
except ImportError:
    dxcam = None

# Hardware DirectInput scancodes for responsive game controls (layout-independent)
SCANCODES = {
    "w": 0x11,
    "a": 0x1E,
    "s": 0x1F,
    "d": 0x20,
    "space": 0x39,
    "shift": 0x2A,
    "esc": 0x01,
}

INPUT_KEYBOARD = 1
KEYEVENTF_SCANCODE = 0x0008
KEYEVENTF_KEYUP = 0x0002


class _KeyBdInput(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _HardwareInput(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _InputUnion(ctypes.Union):
    _fields_ = [("ki", _KeyBdInput), ("hi", _HardwareInput)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("ii", _InputUnion)]


def send_game_scancode(key: str, duration_ms: int = 40) -> None:
    """Inject hardware scancode via Win32 SendInput for DirectX/DirectInput games."""
    code = SCANCODES.get(key.lower())
    if code is None:
        raise ValueError(f"Unknown scancode key: {key}")
    extra = ctypes.c_ulong(0)
    down = _Input(INPUT_KEYBOARD, _InputUnion(ki=_KeyBdInput(0, code, KEYEVENTF_SCANCODE, 0, ctypes.pointer(extra))))
    up = _Input(INPUT_KEYBOARD, _InputUnion(ki=_KeyBdInput(0, code, KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP, 0, ctypes.pointer(extra))))
    ctypes.windll.user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(down))
    time.sleep(max(0.005, duration_ms / 1000.0))
    ctypes.windll.user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(up))


class FastDXGICaptureRing:
    """Async DXGI Desktop Duplication ring buffer (60-240 FPS) decoupled from model inference."""

    def __init__(self, target_fps: int = ${targetFps}):
        self.target_fps = target_fps
        self.camera = dxcam.create(output_color="BGR") if dxcam else None
        self.running = False

    def start(self) -> None:
        if self.camera and not self.running:
            self.camera.start(target_fps=self.target_fps, video_mode=True)
            self.running = True

    def latest_frame(self) -> Optional[Any]:
        if not self.camera:
            return None
        return self.camera.get_latest_frame() if self.running else self.camera.grab()

    def stop(self) -> None:
        if self.camera and self.running:
            self.camera.stop()
            self.running = False


class AdaptiveHintStore:
    """Lets any model/subscription store improved UI anchors & fast capture profiles per app."""

    def __init__(self, path: Path):
        self.path = path
        self.data: Dict[str, Any] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def record(self, window_key: str, transport: str, latency_ms: float, anchor_note: str = "") -> None:
        if not ${adaptiveEnabled ? 'True' : 'False'}:
            return
        entry = self.data.get(window_key, {"samples": 0, "avg_ms": 0.0})
        n = entry["samples"] + 1
        entry["samples"] = n
        entry["avg_ms"] = round(((entry["avg_ms"] * (n - 1)) + latency_ms) / n, 1)
        entry["preferred_transport"] = transport
        if anchor_note:
            entry["anchor_note"] = anchor_note
        self.data[window_key] = entry
        self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")


class VirtualAgentSeat:
    def __init__(self, profile: Dict[str, Any]):
        self.id = profile["id"]
        self.name = profile["name"]
        self.short_tag = profile.get("shortTag", self.name[:12])
        self.account = profile.get("accountLabel", "default")
        self.color = profile.get("cursorColor", "#0067C0")
        self.endpoint = profile["endpoint"]
        self.permissions = profile.get("permissions", {})
        self.warm_until = 0.0

    def send_background_key(self, hwnd: int, vk_code: int) -> None:
        if not self.permissions.get("virtualInput", True):
            raise PermissionError(f"{self.name} lacks virtualInput permission.")
        # PostMessage targets the window directly without stealing OS focus or physical keyboard
        win32api.PostMessage(hwnd, win32con.WM_KEYDOWN, vk_code, 0)
        win32api.PostMessage(hwnd, win32con.WM_KEYUP, vk_code, 0)

    def send_background_click(self, hwnd: int, x: int, y: int) -> None:
        if not self.permissions.get("virtualInput", True):
            raise PermissionError(f"{self.name} lacks virtualInput permission.")
        lparam = win32api.MAKELONG(x, y)
        win32api.PostMessage(hwnd, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, lparam)
        win32api.PostMessage(hwnd, win32con.WM_LBUTTONUP, 0, lparam)

    async def dispatch_compact(self, ui_delta: str, task: str) -> str:
        # Warm session reuse avoids redundant health probing on every turn
        if time.time() > self.warm_until:
            self.warm_until = time.time() + (${cacheTtl} * 60)
        if self.endpoint.startswith("cli://"):
            cmd = self.endpoint.replace("cli://", "", 1).split()
            proc = subprocess.run(cmd + [f"{task}\\nUI_DELTA:{ui_delta}"], capture_output=True, text=True, check=False)
            return proc.stdout.strip() or proc.stderr.strip()
        return f"[{self.short_tag} | {self.account}] Ready via {self.endpoint} (snapshot=${snapshotMode}, input=${inputTransport})"


def capture_ui_tree_delta(previous_signature: str) -> tuple[str, bool]:
    hwnd = win32gui.GetForegroundWindow()
    title = win32gui.GetWindowText(hwnd)
    sig = f"{hwnd}:{title}"
    return sig, sig != previous_signature


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True, help="Path to agent-config.json")
    args = parser.parse_args()

    config_path = Path(args.config)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    hints = AdaptiveHintStore(config_path.parent / "adaptive_hints.json")
    capture_ring = FastDXGICaptureRing(target_fps=${targetFps})
    seats = [VirtualAgentSeat(p) for p in config.get("providers", [])]

    print(f"Loaded {len(seats)} parallel virtual seats (default: ${activeAgent.name})")
    print("Input transport: ${inputTransport} | Capture backend: ${snapshotMode} | Target FPS: ${targetFps}")
    print("Physical user mouse stays unlocked in Co-Work; Control override threshold: ${thresholdPx} px")

    sig, changed = capture_ui_tree_delta("")
    hints.record(sig or "desktop", "${inputTransport}", 1.2, "initial warm attach")
    print(f"Initial UI-tree delta: {sig} (changed={changed}, dxcam_ready={capture_ring.camera is not None})")


if __name__ == "__main__":
    asyncio.run(main())
`;
}
