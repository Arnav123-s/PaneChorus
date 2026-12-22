import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { AgentTask, Approval } from './types.ts';
import { Ear } from './recorder.ts';
import { news, readVoice, soundOf, understand } from './voice.ts';

const agents = [{ id: 'a', name: 'Mo' }, { id: 'b', name: 'Mochi' }];

test('a spoken task can name its agent', () => {
  assert.deepEqual(understand('Mochi, open Calculator', agents), { kind: 'task', agentId: 'b', text: 'Open Calculator' });
  assert.deepEqual(understand('Mo, write a list.', agents), { kind: 'task', agentId: 'a', text: 'Write a list' });
  assert.deepEqual(understand('Move the file', agents), { kind: 'task', text: 'Move the file' });
});

test('a name that was heard a little differently still counts', () => {
  const team = [{ id: 'b', name: 'Mochi' }, { id: 'c', name: 'Biscuit' }];
  assert.equal((understand('Moshi, open Calculator', team) as { agentId?: string }).agentId, 'b');
  assert.equal((understand('Hey Mo chi open it', team) as { agentId?: string }).agentId, undefined);
  assert.equal((understand('Biscuits, write a list.', team) as { agentId?: string }).agentId, 'c');
  assert.equal((understand('Open Calculator', [{ id: 'o', name: 'Owen' }]) as { agentId?: string }).agentId, undefined);
});

test('it notices when somebody stops talking, also in a noisy room', () => {
  for (const noise of [0.001, 0.01]) {
    const ear = new Ear();
    let over = 0;
    for (let at = 0; at < 8000 && !over; at += 50) if (ear.hears(at > 1000 && at < 3000 ? 0.12 : noise, at)) over = at;
    assert.ok(ear.spoke && over > 3500 && over < 4200, `${over}`);
  }
  const silent = new Ear();
  assert.equal(silent.hears(0.001, 6000), false);
  assert.equal(silent.hears(0.001, 7100), true);
  assert.equal(silent.spoke, false);
});

test('short orders are for everyone, longer sentences are tasks', () => {
  assert.equal(understand('Pause everyone.', agents).kind, 'pause');
  assert.equal(understand('continue', agents).kind, 'resume');
  assert.equal(understand('stop all agents', agents).kind, 'stop');
  assert.equal(understand('Stop the music in the player', agents).kind, 'task');
});

test('nothing that is said allows a risky step', () => {
  for (const said of ['yes', 'allow', 'allow it', 'approve everything']) assert.equal(understand(said, agents).kind, 'task');
});

test('agents say what is new, and only as much as the user wants', () => {
  const before = { asked: new Set(['old']), working: new Set(['t']) };
  const asks = [{ id: 'old', agentId: 'a', agentName: 'Mo' }, { id: 'new', agentId: 'b', agentName: 'Mochi', detail: 'secret' }] as unknown as Approval[];
  const tasks = [{ id: 't', agentId: 'a', agentName: 'Mo', status: 'completed', summary: 'Opened Calculator.', steps: [] }] as unknown as AgentTask[];
  assert.deepEqual(news(before, asks, tasks, 'off'), []);
  assert.deepEqual(news(before, asks, tasks, 'questions'), [['b', 'Mochi has a question for you.']]);
  assert.equal(news(before, asks, tasks, 'all').length, 2);
});

test('an agent keeps its sound', () => {
  assert.deepEqual(soundOf('agent-1', 5), soundOf('agent-1', 5));
  assert.equal(soundOf('x', 0).voice, -1);
  assert.equal(readVoice({ getItem: () => 'broken' }).talk, 'off');
});
