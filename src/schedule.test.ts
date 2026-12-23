import assert from 'node:assert/strict';
import test from 'node:test';
import { dayOf, heardWhen, newWish, nextSays, whenSays } from './schedule.ts';

const NOW = new Date(2026, 11, 23, 14, 0); // a Wednesday
const plain = (text: string) => text.replace(/\s/g, ' '); // some systems put a narrow space before "AM"
const heard = (text: string) => {
  const wish = heardWhen(text, NOW);
  if (!wish) return null;
  return [wish.task, wish.repeat === 'hours' ? `${wish.hours} h` : wish.repeat === 'once' ? `${wish.date} ${wish.time}` : `${wish.days.join('')} ${wish.time}`];
};

test('a task can say when to do it', () => {
  const cases: [string, string, string][] = [
    ['Every morning, tidy my downloads folder', 'Tidy my downloads folder', '0123456 09:00'],
    ['every morning at 7:30 tidy my downloads folder', 'Tidy my downloads folder', '0123456 07:30'],
    ['Tidy my downloads folder every weekday at 5', 'Tidy my downloads folder', '01234 17:00'],
    ['Tidy my downloads every Monday, Wednesday and Friday at 10.', 'Tidy my downloads', '024 10:00'],
    ['Draw a new wallpaper every Sunday evening', 'Draw a new wallpaper', '6 18:00'],
    ['At 8 every evening, write what I did in Notepad', 'Write what I did in Notepad', '0123456 20:00'],
    ['on weekends at 11 am open the browser', 'Open the browser', '56 11:00'],
    ['Say how much disk space is free daily at noon', 'Say how much disk space is free', '0123456 12:00'],
    ['Every 2 hours tell me how much free space there is', 'Tell me how much free space there is', '2 h'],
    ['Look at my downloads every hour', 'Look at my downloads', '1 h'],
    ['Every three hours, open Calculator', 'Open Calculator', '3 h'],
    ['Tomorrow at 9:15 pm open Calculator', 'Open Calculator', '2026-12-24 21:15'],
    ['Open Calculator tonight', 'Open Calculator', '2026-12-23 21:00'],
    ['Open Calculator today at 3', 'Open Calculator', '2026-12-23 15:00'],
    ['Open Calculator on Friday at 10', 'Open Calculator', '2026-12-25 10:00'],
    ['Next Wednesday open Calculator', 'Open Calculator', '2026-12-30 09:00'],
    ['In 20 minutes, open Calculator', 'Open Calculator', '2026-12-23 14:20'],
    ['Open Calculator in an hour', 'Open Calculator', '2026-12-23 15:00'],
    ['Every night at 2 tidy my desktop', 'Tidy my desktop', '0123456 02:00'],
    ['Every day at 12 am tidy my desktop', 'Tidy my desktop', '0123456 00:00'],
  ];
  for (const [text, task, when] of cases) assert.deepEqual(heard(text), [task, when], text);
});

test('words about time that belong to the task are left alone', () => {
  for (const text of [
    '', 'every day', 'Open Calculator', 'Write a short to-do list for today', 'Write a list for tomorrow morning', 'Look up the news of today', 'Say what I did today',
    'Write that the meeting is tomorrow at 9', 'Open Notepad and write every word in capitals', 'Open Calculator today at 9:00', 'Open Calculator every day at 25',
    'Open Calculator every 5 hours', 'Rename every file in Downloads', 'Work out 9 times 7',
  ]) assert.equal(heard(text), null, text);
});

test('it is said in plain words', () => {
  const wish = { ...newWish(NOW) };
  assert.equal(wish.date, '2026-12-24');
  assert.match(plain(whenSays(wish)), /^Every day at 9:00( AM)?$|^Every day at 09:00$/);
  assert.match(whenSays({ ...wish, days: [0, 1, 2, 3, 4] }), /^Every weekday at /);
  assert.match(whenSays({ ...wish, days: [0, 2, 4] }), /^Every Monday, Wednesday and Friday at /);
  assert.match(whenSays({ ...wish, days: [6] }), /^Every Sunday at /);
  assert.equal(whenSays({ ...wish, repeat: 'hours' }), 'Every hour');
  assert.equal(whenSays({ ...wish, repeat: 'hours', hours: 3 }), 'Every 3 hours');
  assert.match(whenSays({ ...wish, repeat: 'once' }, NOW), /^Once: Tomorrow, /);
  assert.match(nextSays('2026-12-23T18:00:00', NOW), /^Today, /);
  assert.match(nextSays('2026-12-28T18:00:00', NOW), /^Monday, /);
  assert.match(nextSays('2027-01-15T18:00:00', NOW), /15.*2027/);
  assert.match(nextSays('2026-12-22T18:00:00', NOW), /22/);
  assert.equal(dayOf(new Date(2027, 0, 5)), '2027-01-05');
});
