// WS-8 W8 — diff battery for W4's diff.js (diffLines / diffWords).
// Known pairs only: fixture V1->V2 changed block, identical texts,
// empty->text, and word lighting inside a changed line.
// Entry shapes are normalised tolerantly (type/op/status + text/line/word),
// but the SEMANTICS asserted are strict: what was added, removed, unchanged.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const fixture = require(path.join(ROOT, 'web/stonerow/fixtures/stones-fixture.js'));
const V1 = fixture.stones.find((s) => s.id === 'st_0001').content;
const V2 = fixture.stones.find((s) => s.id === 'st_0002').content;

const CANDIDATES = ['web/stonerow/diff.js', 'web/stonerow/diff.mjs'];
async function loadDiff() {
  for (const rel of CANDIDATES) {
    const p = path.join(ROOT, rel);
    if (!fs.existsSync(p)) continue;
    try { return require(p); } catch {}
    try { return await import(p); } catch {}
  }
  assert.fail('W4 diff module not found (looked for: ' + CANDIDATES.join(', ') + ') — implicates ws8/W4-diff');
}
function entriesOf(res) {
  if (!res) return [];
  // diffWords may return { a: [{text, changed}], b: [{text, changed}] }:
  // a-side changed tokens are removals, b-side changed tokens are additions.
  if (Array.isArray(res.a) && Array.isArray(res.b)) {
    const out = [];
    for (const e of res.a) out.push({ type: e.changed ? 'del' : 'same', text: e.text });
    for (const e of res.b) out.push({ type: e.changed ? 'add' : 'same', text: e.text });
    return out;
  }
  if (Array.isArray(res)) return res.flatMap((e) => (e && Array.isArray(e.lines) ? e.lines : [e]));
  for (const k of ['lines', 'entries', 'parts', 'tokens', 'words', 'hunks', 'diff']) {
    if (Array.isArray(res[k])) return res[k].flatMap((e) => (e && Array.isArray(e.lines) ? e.lines : [e]));
  }
  return [];
}
function typeOf(e) { return String((e && (e.type || e.op || e.kind || e.status || e.action)) || '').toLowerCase(); }
function textOf(e) {
  if (typeof e === 'string') return e;
  if (!e) return '';
  for (const k of ['text', 'line', 'content', 'value', 'word']) if (typeof e[k] === 'string') return e[k];
  if (Array.isArray(e.parts)) return e.parts.map(textOf).join('');
  return '';
}
function classify(e) {
  const t = typeOf(e);
  if (/change|modif|replace/.test(t)) return 'change';
  if (/add|insert|new|added/.test(t) || t === '+') return 'add';
  if (/rem|del|remove|removed|deleted/.test(t) || t === '-') return 'remove';
  return 'same';
}
const byClass = (res, cls) => entriesOf(res).filter((e) => { const c = classify(e); return cls === 'changed' ? (c === 'add' || c === 'remove' || c === 'change') : c === cls; });
const cleanWord = (w) => w.replace(/[^\p{L}\p{N}]/gu, '').toLowerCase();

test('diffLines: fixture V1 -> V2 changed block lights exactly the changed lines', async () => {
  const diff = await loadDiff();
  assert.equal(typeof diff.diffLines, 'function', 'diff.js must export diffLines');
  const res = diff.diffLines(V1, V2);
  const removed = byClass(res, 'remove').map(textOf).join('\n');
  const added = byClass(res, 'add').map(textOf).join('\n');
  const changed = byClass(res, 'changed').map(textOf).join('\n');
  const same = byClass(res, 'same').map(textOf).join('\n');
  assert.ok((removed + changed).includes('it writes on the sand and leaves.'), 'old line shown removed/changed; removed=' + JSON.stringify(removed));
  assert.ok((added + changed).includes('it writes on the sand, then takes its words away.'), 'new line shown added/changed; added=' + JSON.stringify(added));
  assert.ok((added + changed).includes('- a gull, watching'), 'new list line shown added');
  assert.ok(same.includes('# Tide Verses'), 'untouched title line stays unlit (same)');
  assert.ok(same.includes('- first light'), 'untouched list line stays unlit (same)');
});

test('diffLines: identical texts light nothing', async () => {
  const diff = await loadDiff();
  const res = diff.diffLines(V2, V2);
  assert.equal(byClass(res, 'changed').length, 0, 'no added/removed/changed entries for identical texts');
  assert.ok(entriesOf(res).length > 0, 'entries exist and are all unchanged');
});

test('diffLines: empty -> text marks every line added, none removed', async () => {
  const diff = await loadDiff();
  const res = diff.diffLines('', V1);
  const expected = V1.split('\n').length; // every split line, blank lines included, is an addition
  assert.equal(byClass(res, 'remove').length, 0);
  assert.equal(byClass(res, 'add').length, expected, 'every line of the text (split lines, blanks included) is an addition');
  assert.ok(byClass(res, 'add').map(textOf).join('\n').includes('# Tide Verses'));
});

test('diffWords: word lighting inside a changed line', async () => {
  const diff = await loadDiff();
  assert.equal(typeof diff.diffWords, 'function', 'diff.js must export diffWords');
  const oldLine = 'it writes on the sand and leaves.';
  const newLine = 'it writes on the sand, then takes its words away.';
  const res = diff.diffWords(oldLine, newLine);
  const words = (cls) => byClass(res, cls).map((e) => cleanWord(textOf(e))).filter(Boolean);
  const same = words('same'), removed = [...words('remove'), ...words('change')], added = [...words('add'), ...words('change')];
  for (const w of ['it', 'writes', 'on', 'the']) assert.ok(same.includes(w), 'shared word "' + w + '" stays unlit');
  // 'sand' gains a comma in the new line (sand -> sand,): its token changed, so
  // it may be lit as a changed pair — but it must be recognised on BOTH sides.
  assert.ok(same.includes('sand') || (removed.includes('sand') && added.includes('sand')),
    'word "sand" is recognised on both sides (unlit, or as a changed pair for its new comma)');
  assert.ok(removed.includes('leaves'), 'removed word "leaves" is lit');
  assert.ok(removed.includes('and'), 'removed word "and" is lit');
  for (const w of ['then', 'takes', 'its', 'words', 'away']) assert.ok(added.includes(w), 'added word "' + w + '" is lit');
});

test('diffWords: identical line lights nothing', async () => {
  const diff = await loadDiff();
  const res = diff.diffWords('the tide comes in at dawn', 'the tide comes in at dawn');
  assert.equal(byClass(res, 'changed').length, 0);
});
