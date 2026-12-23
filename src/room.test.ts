import assert from 'node:assert/strict';
import test from 'node:test';
import { APART, misplaced, roomFor, type Place } from './room.ts';

const pet = (home: number, to = 0, at = to, y = 0): Place => ({ home, y, at, to });

test('a pet stays inside the meadow and clear of the others', () => {
  assert.deepEqual(roomFor(pet(300), [], 600), [-260, 260]);
  assert.deepEqual(roomFor(pet(300), [pet(200), pet(420)], 600), [-(100 - APART), 120 - APART]);
  assert.deepEqual(roomFor(pet(300), [pet(200, 0, 0, 90)], 600), [-260, 260], 'another row is not in the way');
  // The neighbour walks away, but must be able to come home. And it is still where it started.
  assert.deepEqual(roomFor(pet(300), [pet(200, -90)], 600)[0], -(100 - APART));
  assert.deepEqual(roomFor(pet(300), [pet(200, 0, 30)], 600)[0], -(70 - APART));
  assert.deepEqual(roomFor(pet(20), [], 40), [0, 0], 'no room at all');
});

test('however they stroll, no two pets ever cover each other', () => {
  let seed = 7;
  const luck = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let round = 0; round < 300; round++) {
    const width = 300 + luck() * 700;
    const pets = [0, 1, 2, 3].map((n) => pet(width / 2 + (n - 1.5) * (APART + 5 + (width > 500 ? luck() * 10 : -2))));
    for (let step = 0; step < 60; step++) {
      const n = Math.floor(luck() * 4);
      const [from, to] = roomFor(pets[n], pets.filter((_, i) => i !== n), width);
      assert.ok(from <= 0 && to >= 0, 'home is always allowed');
      pets[n].at += (pets[n].to - pets[n].at) * luck(); // somewhere on its way when it changes its mind
      pets[n].to = luck() < 0.3 ? 0 : from + luck() * (to - from);
      pets.forEach((p) => { if (luck() < 0.5) p.at = p.to; });
      for (let i = 1; i < 4; i++) {
        const gap = pets[i].home + pets[i].at - pets[i - 1].home - pets[i - 1].at;
        assert.ok(gap >= APART - 0.01, `${gap} in round ${round}`);
      }
    }
  }
});

test('after a change of the window it notices who is outside or on top of another', () => {
  assert.equal(misplaced([pet(100), pet(200)], 300), false);
  assert.equal(misplaced([pet(100), pet(200, 80)], 300), true);
  assert.equal(misplaced([pet(100, 60), pet(200)], 300), true);
  assert.equal(misplaced([pet(100), pet(150)], 300), false, 'homes are where the names are');
});
