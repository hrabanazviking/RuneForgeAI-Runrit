// carveword.test.js — tests for web/rawbench/carveword.js (DESIGN §8.1).
// All fixture content is generated inside this file; synthetic only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  CARVE_STATES,
  wordFor,
  CarveWord,
  FixtureSource,
} from '../../web/rawbench/carveword.js';

// A fake target recording every call, in order.
function fakeTarget() {
  const calls = [];
  return {
    calls,
    setText(text) { calls.push({ method: 'setText', value: text }); },
    setTone(tone) { calls.push({ method: 'setTone', value: tone }); },
    get texts() { return calls.filter((c) => c.method === 'setText').map((c) => c.value); },
    get tones() { return calls.filter((c) => c.method === 'setTone').map((c) => c.value); },
    get lastText() { return this.texts[this.texts.length - 1]; },
    get lastTone() { return this.tones[this.tones.length - 1]; },
  };
}

test('CARVE_STATES lists exactly the six engine states in contract order', () => {
  assert.deepEqual([...CARVE_STATES], [
    'settled',
    'carving',
    'dirty',
    'held',
    'two-carvers',
    'failed',
  ]);
});

test('wordFor: settled wording is exact, with ctx.time as HH:MM:SS', () => {
  assert.deepEqual(wordFor('settled', { time: '14:03:27' }), {
    tone: 'moss',
    text: 'Carved ᛫ 14:03:27',
  });
  assert.deepEqual(wordFor('settled', { time: '00:00:00' }), {
    tone: 'moss',
    text: 'Carved ᛫ 00:00:00',
  });
  assert.deepEqual(wordFor('settled', { time: '23:59:59' }), {
    tone: 'moss',
    text: 'Carved ᛫ 23:59:59',
  });
});

test('wordFor: carving wording is exact', () => {
  assert.deepEqual(wordFor('carving'), { tone: 'pulse', text: 'Carving…' });
  assert.deepEqual(wordFor('carving', {}), { tone: 'pulse', text: 'Carving…' });
});

test('wordFor: dirty wording is exact', () => {
  assert.deepEqual(wordFor('dirty'), { tone: 'plain', text: 'Carving soon…' });
});

test('wordFor: held wording is exact', () => {
  assert.deepEqual(wordFor('held'), {
    tone: 'gold',
    text: 'Held in cache — will carve when the hall answers',
  });
});

test('wordFor: two-carvers wording is exact', () => {
  assert.deepEqual(wordFor('two-carvers'), {
    tone: 'gold',
    text: 'Two carvers — see the Stone Row',
  });
});

test('wordFor: failed wording is exact', () => {
  assert.deepEqual(wordFor('failed'), {
    tone: 'blood',
    text: 'The carving failed — your words are held. Try again',
  });
});

test('wordFor: tone mapping for all six states', () => {
  const expected = {
    settled: 'moss',
    carving: 'pulse',
    dirty: 'plain',
    held: 'gold',
    'two-carvers': 'gold',
    failed: 'blood',
  };
  for (const state of CARVE_STATES) {
    assert.equal(wordFor(state, { time: '01:02:03' }).tone, expected[state], state);
  }
});

test('wordFor: unknown states render the failed wording, never silence', () => {
  const failed = {
    tone: 'blood',
    text: 'The carving failed — your words are held. Try again',
  };
  for (const bogus of ['bogus', '', 'SETTLED', 'carved', 'unknown', null, undefined, 42]) {
    assert.deepEqual(wordFor(bogus), failed, String(bogus));
    assert.notEqual(wordFor(bogus).text, '');
  }
});

test('wordFor: returns a fresh object each call', () => {
  const a = wordFor('carving');
  const b = wordFor('carving');
  assert.notEqual(a, b);
  assert.deepEqual(a, b);
});

test('CarveWord renders immediately on construction', () => {
  const target = fakeTarget();
  const source = new FixtureSource('settled', { time: '09:08:07' });
  new CarveWord(target, source);
  assert.equal(target.lastTone, 'moss');
  assert.equal(target.lastText, 'Carved ᛫ 09:08:07');
  assert.equal(target.texts.length, 1);
  assert.equal(target.tones.length, 1);
});

test('CarveWord follows source changes through the fake target', () => {
  const target = fakeTarget();
  const source = new FixtureSource('dirty');
  new CarveWord(target, source);
  assert.equal(target.lastText, 'Carving soon…');
  assert.equal(target.lastTone, 'plain');

  source.set('carving');
  assert.equal(target.lastText, 'Carving…');
  assert.equal(target.lastTone, 'pulse');

  source.set('settled', { time: '18:19:20' });
  assert.equal(target.lastText, 'Carved ᛫ 18:19:20');
  assert.equal(target.lastTone, 'moss');

  source.set('held');
  assert.equal(target.lastText, 'Held in cache — will carve when the hall answers');
  assert.equal(target.lastTone, 'gold');

  source.set('two-carvers');
  assert.equal(target.lastText, 'Two carvers — see the Stone Row');
  assert.equal(target.lastTone, 'gold');

  source.set('failed');
  assert.equal(target.lastText, 'The carving failed — your words are held. Try again');
  assert.equal(target.lastTone, 'blood');

  // One render (tone + text) per state: initial + five changes.
  assert.equal(target.texts.length, 6);
  assert.equal(target.tones.length, 6);
});

test('CarveWord renders the failed wording for an unknown source state', () => {
  const target = fakeTarget();
  const source = new FixtureSource('some-unrecognised-state');
  new CarveWord(target, source);
  assert.equal(target.lastTone, 'blood');
  assert.equal(target.lastText, 'The carving failed — your words are held. Try again');

  source.set('another-bogus-state');
  assert.equal(target.lastTone, 'blood');
  assert.equal(target.lastText, 'The carving failed — your words are held. Try again');
});

test('CarveWord works with a hand-rolled source whose subscribe returns an unsubscribe handle', () => {
  const target = fakeTarget();
  let current = { state: 'carving', ctx: {} };
  const listeners = new Set();
  const source = {
    getState() { return current; },
    subscribe(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
  };
  const word = new CarveWord(target, source);
  assert.equal(target.lastText, 'Carving…');

  current = { state: 'dirty', ctx: {} };
  for (const fn of [...listeners]) fn();
  assert.equal(target.lastText, 'Carving soon…');
  assert.equal(listeners.size, 1);

  // dispose() uses the unsubscribe handle returned by subscribe().
  word.dispose();
  assert.equal(listeners.size, 0);
  const rendersBefore = target.texts.length;
  current = { state: 'failed', ctx: {} };
  for (const fn of [...listeners]) fn();
  assert.equal(target.texts.length, rendersBefore);
});

test('FixtureSource: getState reflects set, subscribe notifies, unsubscribe stops notifications', () => {
  const source = new FixtureSource('dirty');
  assert.deepEqual(source.getState(), { state: 'dirty', ctx: {} });

  const seen = [];
  const unsubscribe = source.subscribe((snapshot) => seen.push(snapshot));
  assert.equal(typeof unsubscribe, 'function');

  source.set('settled', { time: '12:34:56' });
  assert.deepEqual(source.getState(), { state: 'settled', ctx: { time: '12:34:56' } });
  assert.deepEqual(seen, [{ state: 'settled', ctx: { time: '12:34:56' } }]);

  unsubscribe();
  source.set('carving');
  assert.equal(seen.length, 1);
  assert.deepEqual(source.getState(), { state: 'carving', ctx: {} });
});

test('CarveWord dispose via FixtureSource unsubscribe stops renders', () => {
  const target = fakeTarget();
  const source = new FixtureSource('carving');
  const word = new CarveWord(target, source);
  assert.equal(target.texts.length, 1);
  word.dispose();
  source.set('failed');
  source.set('settled', { time: '01:01:01' });
  assert.equal(target.texts.length, 1);
  assert.equal(target.lastText, 'Carving…');
  // dispose is idempotent.
  word.dispose();
});
