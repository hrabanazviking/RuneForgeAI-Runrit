// taskbox.test.js — WS-5 W8 (coordinator-completed). Run: node --test tests/web/fairview/taskbox.test.js
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { computeTaskToggle, bindTaskBoxes } from '../../../web/fairview/taskbox.js';

function apply(text, edit) {
  return text.slice(0, edit.start) + edit.insert + text.slice(edit.end);
}

const DOC = '# Chores\n\n- [ ] sweep the hall\n- [x] feed the ravens\n- [X] oil the gate\n';
// line 3 = '- [ ] sweep the hall' -> bracket inner char at col 3
// line 4 = '- [x] feed the ravens' -> col 3
// line 5 = '- [X] oil the gate'    -> col 3

test('check an unchecked box: exact offsets, verified by applying', () => {
  const r = computeTaskToggle(DOC, 3, 3, true);
  assert.equal(r.ok, true);
  assert.equal(r.edit.end - r.edit.start, 1);
  assert.equal(r.edit.insert, 'x');
  assert.equal(apply(DOC, r.edit), DOC.replace('- [ ] sweep', '- [x] sweep'));
});

test('uncheck a checked box', () => {
  const r = computeTaskToggle(DOC, 4, 3, false);
  assert.equal(r.ok, true);
  assert.equal(apply(DOC, r.edit), DOC.replace('- [x] feed', '- [ ] feed'));
});

test('capital [X] unchecks too', () => {
  const r = computeTaskToggle(DOC, 5, 3, false);
  assert.equal(r.ok, true);
  assert.equal(r.edit.insert, ' ');
  assert.equal(apply(DOC, r.edit), DOC.replace('- [X] oil', '- [ ] oil'));
});

test('CRLF document: offsets stay exact (\\r counts as a line character)', () => {
  const crlf = 'one\r\n- [ ] two\r\nthree\r\n';
  const r = computeTaskToggle(crlf, 2, 3, true);
  assert.equal(r.ok, true);
  assert.equal(apply(crlf, r.edit), 'one\r\n- [x] two\r\nthree\r\n');
});

test('already in the wanted state -> refusal already', () => {
  assert.deepEqual(computeTaskToggle(DOC, 4, 3, true), { ok: false, reason: 'already' });
  assert.deepEqual(computeTaskToggle(DOC, 3, 3, false), { ok: false, reason: 'already' });
});

test('self-heal within the same line when checkCol drifted', () => {
  // A caller holding a col computed for a "* " marker against a "- " line, etc.:
  // any wrong col on the right line still lands on the line's own bracket.
  const r = computeTaskToggle(DOC, 3, 9, true);
  assert.equal(r.ok, true);
  assert.equal(apply(DOC, r.edit), DOC.replace('- [ ] sweep', '- [x] sweep'));
});

test('a bare space in prose is not a task box (bracket context required)', () => {
  const prose = 'hello world, no tasks here\n';
  const r = computeTaskToggle(prose, 1, 5, true);
  assert.deepEqual(r, { ok: false, reason: 'not-a-task-line' });
});

test('task edited away -> not-a-task-line; the pattern on OTHER lines is never touched', () => {
  const doc = 'plain line\n- [ ] real task\n';
  assert.deepEqual(computeTaskToggle(doc, 1, 3, true), { ok: false, reason: 'not-a-task-line' });
});

test('srcLine past EOF -> no-such-line', () => {
  assert.deepEqual(computeTaskToggle(DOC, 99, 3, true), { ok: false, reason: 'no-such-line' });
  assert.deepEqual(computeTaskToggle(DOC, 0, 3, true), { ok: false, reason: 'no-such-line' });
});

// ---- bindTaskBoxes over a fake root/env ----

function fakeInput({ line, col, checked }) {
  return {
    checked,
    classList: { contains: (c) => c === 'task-box' },
    getAttribute: (n) => (n === 'data-src-line' ? String(line) : String(col)),
  };
}
function fakeRoot() {
  const listeners = new Map();
  return {
    addEventListener: (t, fn) => listeners.set(t, fn),
    removeEventListener: (t, fn) => { if (listeners.get(t) === fn) listeners.delete(t); },
    fire: (t, ev) => { const fn = listeners.get(t); if (fn) fn(ev); },
    has: (t) => listeners.has(t),
  };
}
function fakeEnv(text) {
  return {
    text,
    carved: 0,
    refusals: [],
    getText() { return this.text; },
    applyEdit(edit) { this.text = apply(this.text, edit); return true; },
    noteCarved() { this.carved++; },
    onRefusal(reason) { this.refusals.push(reason); },
  };
}

test('bindTaskBoxes: a check applies the edit and notes the carve', () => {
  const root = fakeRoot();
  const env = fakeEnv('- [ ] sweep the hall\n');
  const binding = bindTaskBoxes(root, env);
  const input = fakeInput({ line: 1, col: 3, checked: true });
  root.fire('change', { target: input });
  assert.equal(env.text, '- [x] sweep the hall\n');
  assert.equal(env.carved, 1);
  assert.deepEqual(env.refusals, []);
  binding.destroy();
  assert.equal(root.has('change'), false);
});

test('bindTaskBoxes: a stale anchor reverts the box and reports the refusal', () => {
  const root = fakeRoot();
  const env = fakeEnv('the task was rewritten away\n');
  bindTaskBoxes(root, env);
  const input = fakeInput({ line: 1, col: 3, checked: true });
  root.fire('change', { target: input });
  assert.equal(env.text, 'the task was rewritten away\n');
  assert.equal(input.checked, false); // fell back to the source's truth
  assert.deepEqual(env.refusals, ['not-a-task-line']);
  assert.equal(env.carved, 0);
});

test('bindTaskBoxes: non-task-box targets are ignored', () => {
  const root = fakeRoot();
  const env = fakeEnv('- [ ] sweep\n');
  bindTaskBoxes(root, env);
  root.fire('change', { target: { classList: { contains: () => false }, checked: true } });
  assert.equal(env.text, '- [ ] sweep\n');
  assert.equal(env.carved, 0);
});
