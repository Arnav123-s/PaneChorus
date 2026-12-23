import assert from 'node:assert/strict';
import test from 'node:test';
import { completeMention, DEFAULT_PERMISSIONS, filterAgents, filterSessions, formatTime, handleOf, lasted, mentionMatches, moodOf, plainStep, plainSummary, rarest, tagFollows, tagOf, teamsOf, originOf } from './labels.ts';
import type { AgentProfile, AgentTask, SessionRecord } from './types.ts';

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

test('steps and results are told in everyday words', () => {
  assert.equal(plainStep({ title: 'Write 25 characters into edit "Text Editor"' }), 'Write the text');
  assert.equal(plainStep({ title: 'Open notepad' }), 'Open Notepad');
  assert.equal(plainStep({ title: 'Click button "7"' }), 'Click “7”');
  assert.equal(plainStep({ title: 'Switch to window w1' }), 'Go to the right window');
  const step = { id: 's', title: 'Open paint', detail: '', action: 'open_app', app: '', riskCategory: 'none', status: 'completed', result: 'Opened it.' } as const;
  assert.equal(plainSummary({ status: 'completed', summary: 'Open paint: Opened it.', steps: [step] }), 'All done!');
  assert.equal(plainSummary({ status: 'completed', summary: '128 times 46 is 5888.', steps: [step] }), '128 times 46 is 5888.');
  assert.equal(plainSummary({ status: 'completed', summary: 'Run a command: 12 GB free', steps: [{ ...step, action: 'run_command', title: 'Run a command', result: '12 GB free' }] }), '12 GB free');
  assert.equal(plainSummary({ status: 'completed', summary: 'Look up Paris: A city.', steps: [{ ...step, action: 'look_up', title: 'Look up Paris', result: 'A city.' }] }), 'A city.');
  assert.equal(plainSummary({ status: 'failed', summary: 'Open paint: Opened it.', steps: [step] }), 'Open paint: Opened it.');
});

test('the cat shows what the agent really does', () => {
  assert.equal(moodOf({ status: 'awaiting_approval' }), 'asking');
  assert.equal(moodOf(undefined, { paused: true, lastStatus: 'ready' }), 'sleeping');
  assert.equal(moodOf(undefined, { lastStatus: 'offline' }), 'away');
  assert.equal(moodOf(undefined, { lastStatus: 'ready' }), 'idle');
});

test('a shared goal stays together until its last part is done', () => {
  const part = (id: string, team: string, status: AgentTask['status']) => ({ id, team, goal: 'Plan a party', status }) as AgentTask;
  const teams = teamsOf([part('1', 't1', 'completed'), part('2', '', 'acting'), part('3', 't1', 'acting'), part('4', 't2', 'completed')]);
  assert.deepEqual(teams.map((t) => [t.goal, t.parts.map((p) => p.id)]), [['Plan a party', ['1', '3']]]);
});

test('says which model works, and on whose account', () => {
  assert.equal(originOf({ provider: 'claude_cli', model: 'default', lastModel: 'claude-opus-5-6[1m]', paidBy: 'Claude Max plan' }), 'claude-opus-5-6 · Claude Max plan');
  assert.equal(originOf({ provider: 'codex_cli', model: 'default' }), 'Codex CLI');
  assert.equal(originOf({ provider: 'openai_compatible', model: 'qwen2.5:7b', paidBy: 'on this computer' }), 'qwen2.5:7b · on this computer');
});

test('a new agent gets what the others have least', () => {
  assert.equal(rarest(['cat', 'dog', 'frog'], []), 'cat');
  assert.equal(rarest(['cat', 'dog', 'frog'], ['cat', 'dog', 'cat']), 'frog');
  assert.equal(rarest(['cat', 'dog'], ['cat', 'dog', 'cat']), 'dog');
});

test('the name on the cursor goes along with the name, unless it is one of its own', () => {
  assert.equal(tagFollows('Local Ollama', 'Ollama'), true);
  assert.equal(tagFollows('Claude Code CLI', 'ClaudeCode'), true);
  assert.equal(tagFollows('Claude for work', 'CW'), false);
  assert.equal(tagFollows('', ''), true);
  assert.equal(tagOf(' My helper for letters '), 'My helper for');
});

test('times and durations read like speech', () => {
  const now = new Date(2026, 11, 23, 0, 30);
  assert.doesNotMatch(formatTime(new Date(2026, 11, 23, 0, 5).toISOString(), now), /Dec|Yesterday/);
  assert.match(formatTime(new Date(2026, 11, 22, 23, 55).toISOString(), now), /^Yesterday, /);
  assert.match(formatTime(new Date(2026, 11, 20, 9, 5).toISOString(), now), /20/);
  assert.match(formatTime(new Date(2025, 11, 20, 9, 5).toISOString(), now), /2025/);
  assert.deepEqual([0, 59.6, 65, 120, 3600, 7380].map(lasted), ['0 s', '1 min', '1 min 5 s', '2 min', '1 h', '2 h 3 min']);
});
