// toggle.test.js — WS-5 crew W7: tests for web/fairview/toggle.js
// (DESIGN.md §6.3, the Raw ⇄ Fair mode toggle).
//
// Hand-rolled fake elements / host / clock only; fixtures are SYNTHETIC.
// toggle.js imports blockAtLine from ./anchors.js (W6's module); in this
// worktree that import resolves to the clearly-marked STUB anchors.js
// shipped beside toggle.js, which implements the contracted shapes
// ({ srcLine, srcEnd, index }) over the fixture below. The coordinator
// discards the stub at integration.

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createModeToggle, FADE_MS, FADE_MID_MS } from '../../../web/fairview/toggle.js';

// ---------- fakes ----------

class FakeEl {
  constructor() {
    this._classes = new Set();
    this._attrs = new Map();
    this._listeners = new Map();
    this.children = [];
    this.focusCount = 0;
    const classes = this._classes;
    this.classList = {
      add: (...cs) => cs.forEach((c) => classes.add(c)),
      remove: (...cs) => cs.forEach((c) => classes.delete(c)),
      contains: (c) => classes.has(c),
    };
  }
  setAttribute(k, v) { this._attrs.set(k, String(v)); }
  getAttribute(k) { return this._attrs.has(k) ? this._attrs.get(k) : null; }
  addEventListener(type, fn) {
    if (!this._listeners.has(type)) this._listeners.set(type, []);
    this._listeners.get(type).push(fn);
  }
  removeEventListener(type, fn) {
    const arr = this._listeners.get(type) || [];
    this._listeners.set(type, arr.filter((f) => f !== fn));
  }
  dispatch(type, ev = {}) {
    ev.type = type;
    if (typeof ev.preventDefault !== 'function') {
      ev.preventDefault = () => { ev.defaultPrevented = true; };
    }
    for (const fn of [...(this._listeners.get(type) || [])]) fn(ev);
    return ev;
  }
  focus() { this.focusCount++; FakeEl.lastFocused = this; }
  querySelectorAll(sel) {
    if (sel === '[data-mode]') return this.children.filter((c) => c.getAttribute('data-mode'));
    return [];
  }
}
FakeEl.lastFocused = null;

function makeClock() {
  let now = 0;
  const timers = [];
  const setTimeoutFn = (fn, ms) => { timers.push({ at: now + ms, fn }); return timers.length; };
  const advance = (ms) => {
    now += ms;
    for (;;) {
      timers.sort((a, b) => a.at - b.at);
      const i = timers.findIndex((t) => t.at <= now);
      if (i < 0) break;
      const [t] = timers.splice(i, 1);
      t.fn();
    }
  };
  return { setTimeoutFn, advance, pending: () => timers.length };
}

function makeHost(over = {}) {
  const calls = [];
  const host = {
    calls,
    mode: over.mode ?? 'raw',
    cursorLine: over.cursorLine ?? 1,
    topLine: over.topLine ?? 1,
    topBlockIndex: over.topBlockIndex ?? 0,
    getMode() { return this.mode; },
    applyMode(m) { calls.push(['applyMode', m]); this.mode = m; },
    getCursorLine() { return this.cursorLine; },
    setCursorLine(n) { calls.push(['setCursorLine', n]); this.cursorLine = n; },
    getTopLine() { return this.topLine; },
    scrollToLine(n) { calls.push(['scrollToLine', n]); },
    getTopBlockIndex() { return this.topBlockIndex; },
    scrollToBlock(i) { calls.push(['scrollToBlock', i]); },
  };
  return host;
}

// Synthetic fixture: block 2 is a nested list spanning lines 6-9.
const BLOCKS = [
  { srcLine: 1, srcEnd: 1, index: 0 },
  { srcLine: 3, srcEnd: 5, index: 1 },
  { srcLine: 6, srcEnd: 9, index: 2 },
  { srcLine: 11, srcEnd: 14, index: 3 },
];

function makeRig(over = {}) {
  const toggleEl = new FakeEl();
  toggleEl.setAttribute('role', 'radiogroup');
  const rawBtn = new FakeEl();
  rawBtn.setAttribute('data-mode', 'raw');
  rawBtn.setAttribute('role', 'radio');
  const fairBtn = new FakeEl();
  fairBtn.setAttribute('data-mode', 'fair');
  fairBtn.setAttribute('role', 'radio');
  toggleEl.children = [rawBtn, fairBtn];
  const rawEl = new FakeEl();
  const fairEl = new FakeEl();
  fairEl.classList.add('hidden'); // raw is the opening view (DESIGN §6.2)
  const doc = new FakeEl();
  const clock = makeClock();
  const host = makeHost(over.host);
  const api = createModeToggle({
    toggleEl, rawEl, fairEl, blocks: BLOCKS, host, doc,
    reducedMotion: over.reducedMotion ?? false,
    setTimeoutFn: clock.setTimeoutFn,
  });
  return { toggleEl, rawBtn, fairBtn, rawEl, fairEl, doc, clock, host, api };
}

const callsOf = (host, name) => host.calls.filter((c) => c[0] === name);

// ---------- tests ----------

test('creation syncs aria-checked and roving tabindex from the host mode', () => {
  const { rawBtn, fairBtn, api } = makeRig();
  assert.equal(api.getMode(), 'raw');
  assert.equal(rawBtn.getAttribute('aria-checked'), 'true');
  assert.equal(fairBtn.getAttribute('aria-checked'), 'false');
  assert.equal(rawBtn.getAttribute('tabindex'), '0');
  assert.equal(fairBtn.getAttribute('tabindex'), '-1');
});

test('raw->fair landing: cursor line inside a nested block and top line land by block', () => {
  // cursor on line 8 (inside nested list block 2); top line 4 (block 1)
  const r = makeRig({ host: { cursorLine: 8, topLine: 4 } });
  r.api.setMode('fair');
  // mode word changes at the START of the switch...
  assert.deepEqual(callsOf(r.host, 'applyMode'), [['applyMode', 'fair']]);
  assert.equal(r.api.getMode(), 'fair');
  // ...but the landing waits for the midpoint swap
  assert.equal(callsOf(r.host, 'scrollToBlock').length, 0);
  r.clock.advance(FADE_MID_MS);
  assert.deepEqual(callsOf(r.host, 'scrollToBlock'), [['scrollToBlock', 1]]);
  r.clock.advance(FADE_MS);
  // the fair cursor remembers block 2: going back lands the raw cursor on line 6
  r.host.topBlockIndex = 0;
  r.api.setMode('raw');
  r.clock.advance(FADE_MID_MS);
  assert.deepEqual(callsOf(r.host, 'setCursorLine'), [['setCursorLine', 6]]);
});

test('fair->raw landing: scroll to top block srcLine, cursor to fair cursor block srcLine', () => {
  const r = makeRig({ host: { cursorLine: 12, topLine: 11 } });
  r.api.setMode('fair');
  r.clock.advance(FADE_MS);
  // fair cursor = block 3 (cursor line 12); reader's top block is 2
  r.host.topBlockIndex = 2;
  r.api.setMode('raw');
  r.clock.advance(FADE_MID_MS);
  assert.deepEqual(callsOf(r.host, 'scrollToLine'), [['scrollToLine', 6]]);
  assert.deepEqual(callsOf(r.host, 'setCursorLine'), [['setCursorLine', 11]]);
});

test('notifyFairBlock changes the raw return line', () => {
  const r = makeRig({ host: { cursorLine: 1, topLine: 1 } });
  r.api.setMode('fair');
  r.clock.advance(FADE_MS);
  r.api.notifyFairBlock(3); // reader clicked block 3 (srcLine 11)
  r.host.topBlockIndex = 1;
  r.api.setMode('raw');
  r.clock.advance(FADE_MID_MS);
  assert.deepEqual(callsOf(r.host, 'scrollToLine'), [['scrollToLine', 3]]);
  assert.deepEqual(callsOf(r.host, 'setCursorLine'), [['setCursorLine', 11]]);
});

test('clicking a segment switches mode', () => {
  const r = makeRig();
  r.fairBtn.dispatch('click');
  assert.equal(r.api.getMode(), 'fair');
  r.clock.advance(FADE_MS);
  r.rawBtn.dispatch('click');
  assert.equal(r.api.getMode(), 'raw');
});

test('Ctrl+E and Cmd+E toggle from anywhere; other keys do not', () => {
  const r = makeRig();
  const ev = r.doc.dispatch('keydown', { key: 'e', ctrlKey: true });
  assert.equal(ev.defaultPrevented, true);
  assert.equal(r.api.getMode(), 'fair');
  r.clock.advance(FADE_MS);
  r.doc.dispatch('keydown', { key: 'E', metaKey: true });
  assert.equal(r.api.getMode(), 'raw');
  r.clock.advance(FADE_MS);
  r.doc.dispatch('keydown', { key: 'e' }); // no modifier: not a toggle
  assert.equal(r.api.getMode(), 'raw');
  r.doc.dispatch('keydown', { key: 'x', ctrlKey: true });
  assert.equal(r.api.getMode(), 'raw');
});

test('toggle() flips the mode both ways', () => {
  const r = makeRig();
  r.api.toggle();
  assert.equal(r.api.getMode(), 'fair');
  r.clock.advance(FADE_MS);
  r.api.toggle();
  assert.equal(r.api.getMode(), 'raw');
});

test('arrow keys move selection AND focus, with roving tabindex and truthful aria-checked', () => {
  const r = makeRig();
  r.toggleEl.dispatch('keydown', { key: 'ArrowRight' });
  assert.equal(r.api.getMode(), 'fair');
  assert.equal(FakeEl.lastFocused, r.fairBtn);
  assert.equal(r.fairBtn.getAttribute('aria-checked'), 'true');
  assert.equal(r.rawBtn.getAttribute('aria-checked'), 'false');
  assert.equal(r.fairBtn.getAttribute('tabindex'), '0');
  assert.equal(r.rawBtn.getAttribute('tabindex'), '-1');
  r.clock.advance(FADE_MS);
  r.toggleEl.dispatch('keydown', { key: 'ArrowRight' }); // wraps to raw
  assert.equal(r.api.getMode(), 'raw');
  assert.equal(FakeEl.lastFocused, r.rawBtn);
  r.clock.advance(FADE_MS);
  r.toggleEl.dispatch('keydown', { key: 'ArrowLeft' }); // wraps to fair
  assert.equal(r.api.getMode(), 'fair');
  assert.equal(FakeEl.lastFocused, r.fairBtn);
  r.clock.advance(FADE_MS);
  r.toggleEl.dispatch('keydown', { key: 'Home' });
  assert.equal(r.api.getMode(), 'raw');
  assert.equal(FakeEl.lastFocused, r.rawBtn);
  r.clock.advance(FADE_MS);
  r.toggleEl.dispatch('keydown', { key: 'End' });
  assert.equal(r.api.getMode(), 'fair');
  assert.equal(FakeEl.lastFocused, r.fairBtn);
  assert.equal(r.fairBtn.getAttribute('aria-checked'), 'true');
  assert.equal(r.rawBtn.getAttribute('tabindex'), '-1');
});

test('setting the already-active mode is a no-op', () => {
  const r = makeRig();
  r.api.setMode('raw');
  assert.deepEqual(r.host.calls, []);
  assert.equal(r.clock.pending(), 0);
  assert.equal(r.rawEl.classList.contains('mode-fade'), false);
  assert.equal(r.fairEl.classList.contains('hidden'), true);
});

test('crossfade timing: both visible before midpoint, exactly one hidden after, classes cleaned at 150ms', () => {
  const r = makeRig();
  r.api.setMode('fair');
  assert.equal(r.rawEl.classList.contains('mode-fade'), true);
  assert.equal(r.fairEl.classList.contains('mode-fade'), true);
  // before the midpoint the hidden classes have not swapped yet
  assert.equal(r.rawEl.classList.contains('hidden'), false);
  assert.equal(r.fairEl.classList.contains('hidden'), true);
  r.clock.advance(FADE_MID_MS - 1);
  assert.equal(r.rawEl.classList.contains('hidden'), false);
  r.clock.advance(1); // midpoint: 75 ms
  assert.equal(r.rawEl.classList.contains('hidden'), true);
  assert.equal(r.fairEl.classList.contains('hidden'), false);
  assert.equal(r.rawEl.classList.contains('mode-fade'), true); // still fading
  r.clock.advance(FADE_MS - FADE_MID_MS); // 150 ms total
  assert.equal(r.rawEl.classList.contains('mode-fade'), false);
  assert.equal(r.fairEl.classList.contains('mode-fade'), false);
  assert.equal(r.clock.pending(), 0);
});

test('reduced motion swaps instantly with no fade classes and immediate landing', () => {
  const r = makeRig({ reducedMotion: true, host: { cursorLine: 4, topLine: 3 } });
  r.api.setMode('fair');
  assert.equal(r.rawEl.classList.contains('hidden'), true);
  assert.equal(r.fairEl.classList.contains('hidden'), false);
  assert.equal(r.rawEl.classList.contains('mode-fade'), false);
  assert.equal(r.fairEl.classList.contains('mode-fade'), false);
  assert.equal(r.clock.pending(), 0);
  assert.deepEqual(callsOf(r.host, 'scrollToBlock'), [['scrollToBlock', 1]]);
});

test('destroy() silences every listener it added', () => {
  const r = makeRig();
  r.api.destroy();
  r.doc.dispatch('keydown', { key: 'e', ctrlKey: true });
  assert.equal(r.api.getMode(), 'raw');
  r.fairBtn.dispatch('click');
  assert.equal(r.api.getMode(), 'raw');
  r.toggleEl.dispatch('keydown', { key: 'ArrowRight' });
  assert.equal(r.api.getMode(), 'raw');
  assert.deepEqual(r.host.calls, []);
});
