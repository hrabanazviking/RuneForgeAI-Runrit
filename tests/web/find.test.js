import { test } from 'node:test';
import assert from 'node:assert/strict';
import { findAll, replaceOne, replaceAll } from '../../web/rawbench/find.js';

test('plain find counts and offsets', () => {
  const { matches, error } = findAll('cat dog cat bird cat', 'cat', {});
  assert.equal(error, null);
  assert.equal(matches.length, 3);
  assert.deepEqual(matches, [
    { start: 0, end: 3 },
    { start: 8, end: 11 },
    { start: 17, end: 20 },
  ]);
});

test('plain mode escapes the query literally', () => {
  const { matches, error } = findAll('a.b acb a.b a+b', 'a.b', {});
  assert.equal(error, null);
  assert.equal(matches.length, 2);
  assert.equal(findAll('a+b aab', 'a+b', {}).matches.length, 1);
  assert.equal(findAll('price (old) price', '(old)', {}).matches.length, 1);
});

test('empty query returns no matches and no error', () => {
  assert.deepEqual(findAll('abc', '', {}), { matches: [], error: null });
  assert.deepEqual(findAll('abc', '', { regex: true }), { matches: [], error: null });
  assert.deepEqual(replaceAll('abc', '', {}, 'x'), { text: 'abc', count: 0 });
});

test('case sensitivity off by default, on when requested', () => {
  const text = 'Cat cat CAT cAt';
  assert.equal(findAll(text, 'cat', {}).matches.length, 4);
  assert.equal(findAll(text, 'cat', { caseSensitive: false }).matches.length, 4);
  assert.equal(findAll(text, 'cat', { caseSensitive: true }).matches.length, 1);
  assert.deepEqual(findAll(text, 'cat', { caseSensitive: true }).matches, [{ start: 4, end: 7 }]);
});

test('case sensitivity applies in regex mode too', () => {
  assert.equal(findAll('Cat cat', 'cat', { regex: true }).matches.length, 2);
  assert.equal(findAll('Cat cat', 'cat', { regex: true, caseSensitive: true }).matches.length, 1);
});

test('whole-word boundaries use word chars [A-Za-z0-9_]', () => {
  const text = 'cat cats scat cat_ _cat cat1 1cat cat.';
  const { matches } = findAll(text, 'cat', { wholeWord: true });
  // Only the standalone first cat and the cat before '.' qualify.
  assert.equal(matches.length, 2);
  assert.deepEqual(matches[0], { start: 0, end: 3 });
  const last = matches[1];
  assert.equal(text.slice(last.start, last.end), 'cat');
  assert.equal(text[last.end], '.');
});

test('whole-word at string edges', () => {
  assert.equal(findAll('cat', 'cat', { wholeWord: true }).matches.length, 1);
  assert.equal(findAll(' cat ', 'cat', { wholeWord: true }).matches.length, 1);
  assert.equal(findAll('scat', 'cat', { wholeWord: true }).matches.length, 0);
});

test('whole-word applies in regex mode', () => {
  const { matches } = findAll('cats cat scat', 'cat', { regex: true, wholeWord: true });
  assert.equal(matches.length, 1);
  assert.deepEqual(matches[0], { start: 5, end: 8 });
});

test('regex find with groups pattern', () => {
  const { matches, error } = findAll('ab12 cd345 ef6', '[a-z]+\\d+', { regex: true, caseSensitive: true });
  assert.equal(error, null);
  assert.equal(matches.length, 3);
});

test('regex groups + $1 replacement', () => {
  const result = replaceAll('john smith jane doe', '(\\w+) (\\w+)', { regex: true, caseSensitive: true }, '$2, $1');
  assert.equal(result.text, 'smith, john doe, jane');
  assert.equal(result.count, 2);
});

test('$& and $9-style replacement handling', () => {
  const r = replaceAll('a1 b2', '([a-z])(\\d)', { regex: true }, '[$&:$1-$2]');
  assert.equal(r.text, '[a1:a-1] [b2:b-2]');
  assert.equal(r.count, 2);
});

test('plain replace does not expand $ patterns', () => {
  const r = replaceAll('cat cat', 'cat', {}, '$1-$&');
  assert.equal(r.text, '$1-$& $1-$&');
  assert.equal(r.count, 2);
});

test('replaceAll count equals findAll count', () => {
  const cases = [
    ['hello world hello', 'hello', {}],
    ['Cat cat CAT', 'cat', {}],
    ['Cat cat CAT', 'cat', { caseSensitive: true }],
    ['one two one two', '\\w+', { regex: true }],
    ['cat cats cat', 'cat', { wholeWord: true }],
    ['nothing here', 'zzz', {}],
  ];
  for (const [text, q, opts] of cases) {
    const found = findAll(text, q, opts);
    const replaced = replaceAll(text, q, opts, 'X');
    assert.equal(replaced.count, found.matches.length, `count mismatch for ${q}`);
  }
});

test('replaceOne replaces exactly the given match', () => {
  const text = 'cat dog cat';
  const { matches } = findAll(text, 'cat', {});
  const r = replaceOne(text, matches[1], 'fox');
  assert.deepEqual(r, { text: 'cat dog fox', count: 1 });
  const r0 = replaceOne(text, matches[0], 'fox');
  assert.equal(r0.text, 'fox dog cat');
});

test('replaceOne with invalid match is a no-op', () => {
  assert.deepEqual(replaceOne('abc', { start: 5, end: 9 }, 'x'), { text: 'abc', count: 0 });
  assert.deepEqual(replaceOne('abc', null, 'x'), { text: 'abc', count: 0 });
});

test('bad regex honesty: error string, empty matches, never throws', () => {
  let result;
  assert.doesNotThrow(() => { result = findAll('abc', '(', { regex: true }); });
  assert.deepEqual(result.matches, []);
  assert.equal(typeof result.error, 'string');
  assert.ok(result.error.length > 0);
  assert.doesNotThrow(() => { result = findAll('abc', '[a-', { regex: true }); });
  assert.equal(typeof result.error, 'string');
  assert.deepEqual(replaceAll('abc', '(', { regex: true }, 'x'), { text: 'abc', count: 0 });
});

test('matches never overlap', () => {
  assert.equal(findAll('aaaa', 'aa', {}).matches.length, 2);
  assert.deepEqual(findAll('aaaa', 'aa', {}).matches, [{ start: 0, end: 2 }, { start: 2, end: 4 }]);
  assert.equal(findAll('aaa', 'aa', {}).matches.length, 1);
  assert.equal(findAll('ababab', 'aba', {}).matches.length, 1);
});

test('zero-width pattern safety: /x*/ on abc terminates with sane matches', () => {
  const { matches, error } = findAll('abc', 'x*', { regex: true });
  assert.equal(error, null);
  assert.equal(matches.length, 4);
  assert.deepEqual(matches, [
    { start: 0, end: 0 }, { start: 1, end: 1 }, { start: 2, end: 2 }, { start: 3, end: 3 },
  ]);
  // No duplicate empty match positions.
  const starts = new Set(matches.map((m) => m.start));
  assert.equal(starts.size, matches.length);
  const r = replaceAll('abc', 'x*', { regex: true }, '-');
  assert.equal(r.count, 4);
  assert.equal(r.text, '-a-b-c-');
});

test('zero-width pattern on empty text terminates', () => {
  const { matches } = findAll('', 'x*', { regex: true });
  assert.equal(matches.length, 1);
  assert.deepEqual(matches[0], { start: 0, end: 0 });
});

test('unicode text offsets are JS string offsets', () => {
  const text = 'x\u{1F30D}y \u{1F30D}';
  const { matches } = findAll(text, '\u{1F30D}', {});
  assert.equal(matches.length, 2);
  assert.deepEqual(matches, [{ start: 1, end: 3 }, { start: 5, end: 7 }]);
  for (const m of matches) assert.equal(text.slice(m.start, m.end), '\u{1F30D}');
  const accented = 'caf\u00E9 caf\u00E9';
  assert.deepEqual(findAll(accented, 'caf\u00E9', {}).matches, [{ start: 0, end: 4 }, { start: 5, end: 9 }]);
  const r = replaceAll(text, '\u{1F30D}', {}, 'E');
  assert.equal(r.text, 'xEy E');
  assert.equal(r.count, 2);
});
