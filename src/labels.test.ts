import assert from 'node:assert/strict';
import test from 'node:test';
import { completeMention, DEFAULT_PERMISSIONS, filterAgents, filterSessions, handleOf, initials, mentionMatches } from './labels.ts';
import type { AgentProfile, SessionRecord } from './types.ts';

const agent = (values: Partial<AgentProfile>): AgentProfile => ({
  id: 'a', name: 'Agent', shortTag: 'Agent', cursorColor: '#0067C0', accountLabel: '', provider: 'openai_compatible',
  model: 'm', endpoint: '', envVarName: '', supportsVision: false, isDefault: false, notes: '',
  permissions: DEFAULT_PERMISSIONS, lastStatus: 'ready', lastMessage: '', lastCheckedAt: null, ...values,
});
const agents = [
  agent({ id: '1', name: 'Local Ollama', shortTag: 'Ollama', model: 'qwen2.5:7b' }),
  agent({ id: '2', name: 'Codex CLI', shortTag: 'Codex', provider: 'codex_cli' }),
  agent({ id: '3', name: 'Claude Code', shortTag: 'Claude Code', provider: 'claude_cli' }),
];

test('mention handles drop spaces and case', () => {
  assert.equal(handleOf(agents[2]), 'claudecode');
  assert.equal(initials('Claude Code'), 'CL');
  assert.equal(initials('--'), '?');
});

test('mentions are suggested only while one is being typed', () => {
  assert.deepEqual(mentionMatches('hello @c', agents).map((a) => a.id), ['2', '3']);
  assert.equal(mentionMatches('hello @', agents).length, 3);
  assert.equal(mentionMatches('mail me@c', agents).length, 0);
  assert.equal(mentionMatches('@codex do it', agents).length, 0);
  assert.equal(completeMention('hello @c', agents[1]), 'hello @codex ');
});

test('agents filter by kind and text', () => {
  assert.deepEqual(filterAgents(agents, 'cli', '').map((a) => a.id), ['2', '3']);
  assert.deepEqual(filterAgents(agents, 'key', '').map((a) => a.id), ['1']);
  assert.deepEqual(filterAgents(agents, 'all', ' QWEN ').map((a) => a.id), ['1']);
});

test('history filters by outcome and text', () => {
  const session = (id: string, status: SessionRecord['status'], command: string) =>
    ({ id, status, command, agentName: 'Local Ollama' }) as SessionRecord;
  const sessions = [session('1', 'completed', 'Open Notepad'), session('2', 'denied', 'Delete files')];
  assert.deepEqual(filterSessions(sessions, 'denied', '').map((s) => s.id), ['2']);
  assert.deepEqual(filterSessions(sessions, 'all', 'notepad').map((s) => s.id), ['1']);
  assert.equal(filterSessions(sessions, 'completed', 'delete').length, 0);
});
