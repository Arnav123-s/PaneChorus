import test from 'node:test';
import assert from 'node:assert/strict';
import {
  createWorkerStepsForApp,
  describeCaptureProfile,
  detectPointerOverride,
  estimateTokenSavingsPercent,
  filterAgents,
  filterSessions,
  generatePowerShellBridge,
  generatePythonRunner,
  generateWindowsConfigJson,
  parseAgentPlanResponse,
  shouldRequireApproval,
  shouldSkipProbe,
  validateAgentConfig,
} from './agentLogic';
import {
  INITIAL_AGENTS,
  INITIAL_EFFICIENCY,
  INITIAL_ROUTING,
  INITIAL_SAFETY_POLICY,
  INITIAL_SESSIONS,
} from '../data/defaults';

test('validateAgentConfig rejects missing fields and invalid protocols', () => {
  const empty = validateAgentConfig({
    name: '',
    provider: 'custom_mcp',
    model: '',
    endpoint: 'ftp://bad.host',
    subscriptionLabel: 'Custom',
    authMode: 'env_token',
    envVarName: 'bad-var',
  });
  assert.equal(empty.valid, false);
  assert.ok(empty.errors.name);
  assert.ok(empty.errors.model);
  assert.ok(empty.errors.endpoint);
  assert.ok(empty.errors.envVarName);

  const valid = validateAgentConfig({
    name: 'Local Ollama Qwen',
    provider: 'local_ollama',
    model: 'qwen2.5vl:7b',
    endpoint: 'http://localhost:11434/v1',
    subscriptionLabel: 'Local GPU',
    authMode: 'none',
  });
  assert.equal(valid.valid, true);
  assert.deepEqual(valid.errors, {});
});

test('filterAgents narrows by category and search query', () => {
  const locals = filterAgents(INITIAL_AGENTS, '', 'local');
  assert.equal(locals.length, 1);
  assert.equal(locals[0].id, 'agent-ollama-local');

  const claude = filterAgents(INITIAL_AGENTS, 'claude', 'subscription');
  assert.equal(claude.length, 1);
  assert.equal(claude[0].provider, 'anthropic_sub');

  const builtin = filterAgents(INITIAL_AGENTS, '', 'builtin');
  assert.equal(builtin.length, 1);
  assert.equal(builtin[0].provider, 'gemini_builtin');
});

test('filterSessions filters by status and search text', () => {
  const denied = filterSessions(INITIAL_SESSIONS, '', 'denied');
  assert.equal(denied.length, 1);
  assert.equal(denied[0].id, 'ses-102');

  const ps = filterSessions(INITIAL_SESSIONS, 'powershell', 'all');
  assert.equal(ps.length, 1);
  assert.equal(ps[0].id, 'ses-103');
});

test('shouldRequireApproval respects safety policy flags', () => {
  assert.equal(shouldRequireApproval('none', INITIAL_SAFETY_POLICY), false);
  assert.equal(shouldRequireApproval('file_delete', INITIAL_SAFETY_POLICY), true);
  assert.equal(shouldRequireApproval('admin_shell', INITIAL_SAFETY_POLICY), true);

  const relaxed = { ...INITIAL_SAFETY_POLICY, confirmFileDelete: false };
  assert.equal(shouldRequireApproval('file_delete', relaxed), false);
  assert.equal(shouldRequireApproval('external_message', relaxed), true);
});

test('detectPointerOverride honors sensitivity threshold', () => {
  assert.equal(detectPointerOverride(100, 100, 118, 100, 'medium'), false);
  assert.equal(detectPointerOverride(100, 100, 130, 100, 'medium'), true);
  assert.equal(detectPointerOverride(100, 100, 116, 100, 'high'), true);
  assert.equal(detectPointerOverride(100, 100, 140, 100, 'low'), false);
});

test('parseAgentPlanResponse clamps coordinates and validates enums', () => {
  const parsed = parseAgentPlanResponse({
    summary: 'Inspect Downloads and delete archive',
    steps: [
      {
        title: 'Bad coords test',
        instruction: 'Click target',
        targetApp: 'unknown_app',
        actionType: 'bogus_action',
        x: 150,
        y: -20,
        riskCategory: 'file_delete',
        resultNote: 'Done',
      },
    ],
  });

  assert.ok(parsed);
  assert.equal(parsed.steps.length, 1);
  assert.equal(parsed.steps[0].targetApp, 'explorer');
  assert.equal(parsed.steps[0].actionType, 'click');
  assert.equal(parsed.steps[0].x, 92);
  assert.equal(parsed.steps[0].y, 10);
  assert.equal(parsed.steps[0].riskCategory, 'file_delete');
  assert.equal(parseAgentPlanResponse({ steps: [] }), null);
});

test('estimateTokenSavingsPercent and shouldSkipProbe work accurately', () => {
  assert.equal(estimateTokenSavingsPercent('ui_delta', 'compact'), 90);
  assert.equal(estimateTokenSavingsPercent('dxgi_game', 'compact'), 78);
  assert.equal(estimateTokenSavingsPercent('active_window', 'balanced'), 58);
  assert.equal(estimateTokenSavingsPercent('full_frame', 'balanced'), 10);
  assert.equal(
    describeCaptureProfile({ ...INITIAL_EFFICIENCY, snapshotMode: 'dxgi_game', targetFps: 120 }),
    'DXGI 120 FPS',
  );

  const now = Date.parse('2026-12-21T11:10:00.000Z');
  const warmAgent = {
    ...INITIAL_AGENTS[0],
    lastStatus: 'ready' as const,
    lastCheckedAt: '2026-12-21T11:00:00.000Z',
  };
  assert.equal(shouldSkipProbe(warmAgent, INITIAL_EFFICIENCY, now), true);

  const erroredAgent = { ...warmAgent, lastStatus: 'error' as const };
  assert.equal(shouldSkipProbe(erroredAgent, INITIAL_EFFICIENCY, now), false);

  const steps = createWorkerStepsForApp('powershell', 'Scan cache');
  assert.equal(steps.length, 2);
  assert.equal(steps[1].targetApp, 'powershell');
});

test('Windows multiseat bridge generators embed active agent, permissions, and efficiency settings', () => {
  const ollama = INITIAL_AGENTS.find((a) => a.id === 'agent-ollama-local')!;
  const jsonText = generateWindowsConfigJson(
    INITIAL_AGENTS,
    ollama.id,
    { ...INITIAL_SAFETY_POLICY, overrideSensitivity: 'high' },
    INITIAL_ROUTING,
    INITIAL_EFFICIENCY,
  );
  const parsed = JSON.parse(jsonText);
  assert.equal(parsed.schema, 'panechorus.windows.multiseat.v3');
  assert.equal(parsed.referenceArchitecture, 'noca-inspired-dxgi-uia-hybrid');
  assert.equal(parsed.bridge.inputMode, 'auto_adaptive');
  assert.equal(parsed.bridge.targetFps, 60);
  assert.equal(parsed.bridge.adaptiveOptimization, true);
  assert.equal(parsed.bridge.adaptiveHintsFile, 'adaptive_hints.json');
  assert.equal(parsed.activeAgentId, 'agent-ollama-local');
  assert.equal(parsed.groupChat.maxAutoTurns, 2);
  assert.equal(parsed.safetyPolicy.overrideSensitivityPx, 14);
  assert.equal(parsed.providers.length, INITIAL_AGENTS.length);
  assert.equal(parsed.providers[0].permissions.virtualInput, true);

  const ps = generatePowerShellBridge(ollama);
  assert.match(ps, /Local Ollama/);
  assert.match(ps, /dxcam/);
  assert.match(ps, /PostMessage/);

  const py = generatePythonRunner(
    ollama,
    { ...INITIAL_SAFETY_POLICY, overrideSensitivity: 'low' },
    { ...INITIAL_EFFICIENCY, snapshotMode: 'dxgi_game', targetFps: 120 },
  );
  assert.match(py, /VirtualAgentSeat/);
  assert.match(py, /PostMessage/);
  assert.match(py, /FastDXGICaptureRing/);
  assert.match(py, /send_game_scancode/);
  assert.match(py, /SendInput/);
  assert.match(py, /AdaptiveHintStore/);
  assert.match(py, /target_fps: int = 120/);
  assert.match(py, /threshold: 56|56 px/);
});
