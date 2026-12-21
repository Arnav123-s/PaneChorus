import { Check, Copy, Download } from 'lucide-react';
import { useMemo, useState } from 'react';
import type { AgentProfile, EfficiencySettings, RoutingConfig, SafetyPolicy } from '../types';
import { AUTH_MODE_LABELS, PROVIDER_LABELS } from '../data/defaults';
import {
  generatePowerShellBridge,
  generatePythonRunner,
  generateWindowsConfigJson,
} from '../utils/agentLogic';

interface BridgeViewProps {
  agents: AgentProfile[];
  activeAgent: AgentProfile;
  safetyPolicy: SafetyPolicy;
  routing: RoutingConfig;
  efficiency: EfficiencySettings;
}

type BridgeFileKey = 'config' | 'powershell' | 'python';

export function BridgeView({
  agents,
  activeAgent,
  safetyPolicy,
  routing,
  efficiency,
}: BridgeViewProps) {
  const [selectedFile, setSelectedFile] = useState<BridgeFileKey>('config');
  const [copiedKey, setCopiedKey] = useState<BridgeFileKey | null>(null);

  const files = useMemo(() => {
    return {
      config: {
        name: 'agent-config.json',
        mime: 'application/json',
        content: generateWindowsConfigJson(
          agents,
          activeAgent.id,
          safetyPolicy,
          routing,
          efficiency,
        ),
      },
      powershell: {
        name: 'panechorus-bridge.ps1',
        mime: 'text/plain',
        content: generatePowerShellBridge(activeAgent),
      },
      python: {
        name: 'panechorus-agent.py',
        mime: 'text/x-python',
        content: generatePythonRunner(activeAgent, safetyPolicy, efficiency),
      },
    };
  }, [agents, activeAgent, safetyPolicy, routing, efficiency]);

  const current = files[selectedFile];

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(current.content);
      setCopiedKey(selectedFile);
      setTimeout(() => setCopiedKey(null), 1800);
    } catch {
      setCopiedKey(null);
    }
  };

  const handleDownload = (file: { name: string; mime: string; content: string }) => {
    const blob = new Blob([file.content], { type: file.mime });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = file.name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-slate-900 dark:text-slate-100">
            Windows 10 & 11 hybrid bridge (UIA + DXGI)
          </h2>
          <p className="text-sm text-slate-600 dark:text-slate-300 mt-1">
            Architecture inspired by NVIDIA NOCA & open-source desktop runners: non-hijacking virtual cursors (UIA + PostMessage) for work apps, plus DXGI Desktop Duplication (60–240 FPS) and SendInput DirectInput scancodes for smooth games.
          </p>
        </div>
        <button
          type="button"
          onClick={() => handleDownload(current)}
          className="inline-flex h-10 items-center gap-1.5 px-4 rounded-md bg-[#0067C0] text-white text-xs font-semibold hover:bg-[#0055A0] transition-colors whitespace-nowrap"
        >
          <Download className="h-4 w-4" />
          Download {current.name}
        </button>
      </div>

      {/* Requirements strip */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 border-y border-slate-200 dark:border-slate-800 py-4 text-xs">
        <div>
          <p className="text-slate-500 dark:text-slate-400">Operating system</p>
          <p className="font-semibold text-slate-900 dark:text-slate-100 mt-0.5">
            Windows 10 (build 19041+) or Windows 11
          </p>
        </div>
        <div>
          <p className="text-slate-500 dark:text-slate-400">Selected default agent</p>
          <p className="font-semibold text-slate-900 dark:text-slate-100 mt-0.5">
            {activeAgent.name} · {PROVIDER_LABELS[activeAgent.provider]}
          </p>
        </div>
        <div>
          <p className="text-slate-500 dark:text-slate-400">Subscription auth mode</p>
          <p className="font-semibold text-slate-900 dark:text-slate-100 mt-0.5">
            {AUTH_MODE_LABELS[activeAgent.authMode]}
          </p>
        </div>
      </div>

      {/* Code Export Panel */}
      <section className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/40">
          <div role="tablist" aria-label="Windows bridge files" className="inline-flex items-center gap-1">
            {(
              [
                ['config', 'agent-config.json'],
                ['powershell', 'panechorus-bridge.ps1'],
                ['python', 'panechorus-agent.py'],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={selectedFile === key}
                onClick={() => setSelectedFile(key)}
                className={`px-3 py-1.5 rounded text-xs font-mono transition-colors whitespace-nowrap ${
                  selectedFile === key
                    ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 shadow-sm border border-slate-200 dark:border-slate-700'
                    : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 whitespace-nowrap"
          >
            {copiedKey === selectedFile ? (
              <>
                <Check className="h-3.5 w-3.5 text-emerald-600" /> Copied
              </>
            ) : (
              <>
                <Copy className="h-3.5 w-3.5" /> Copy
              </>
            )}
          </button>
        </div>

        <pre className="p-4 overflow-x-auto text-xs font-mono leading-relaxed text-slate-800 dark:text-slate-200 bg-slate-950/[0.02] dark:bg-slate-950/60 max-h-[440px]">
          <code>{current.content}</code>
        </pre>
      </section>

      {/* Setup steps */}
      <section className="space-y-2.5 text-sm">
        <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">
          3-step Windows setup
        </h3>
        <ol className="space-y-2 text-xs text-slate-600 dark:text-slate-300 list-decimal list-inside leading-relaxed">
          <li>
            Download all three files into <code className="font-mono text-slate-900 dark:text-slate-100">%USERPROFILE%\.panechorus\</code>.
          </li>
          <li>
            Right-click <code className="font-mono text-slate-900 dark:text-slate-100">panechorus-bridge.ps1</code> and run with PowerShell (installs isolated venv with <code className="font-mono">pywinauto</code>, <code className="font-mono">pywin32</code>, <code className="font-mono">uiautomation</code>, <code className="font-mono">aiohttp</code>, <code className="font-mono">dxcam</code>, and <code className="font-mono">numpy</code>).
          </li>
          <li>
            Productivity apps stay on non-hijacking <code className="font-mono">PostMessage</code> / UIA cursors while games use the async <code className="font-mono">dxcam</code> ring buffer and hardware <code className="font-mono">SendInput</code> scancodes. Models record faster UI anchors locally in <code className="font-mono">adaptive_hints.json</code>.
          </li>
        </ol>
      </section>
    </div>
  );
}
