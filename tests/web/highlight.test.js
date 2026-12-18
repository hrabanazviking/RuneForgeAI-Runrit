import { test } from 'node:test';
import assert from 'node:assert/strict';
import { highlightLine, highlightDocument, initialState } from '../../web/rawbench/highlight.js';

// --- helpers -------------------------------------------------------------
function assertTiling(line, spans) {
  // THE PAINT LAW: concatenating span texts === the original line,
  // spans tile [0, line.length) with no gaps and no overlaps.
  assert.equal(spans.map(s => line.slice(s.start, s.end)).join(''), line, `concat mismatch for ${JSON.stringify(line)}`);
  let cur = 0;
  for (const s of spans) {
    assert.equal(s.start, cur, `gap/overlap at ${s.start} in ${JSON.stringify(line)}`);
    assert.ok(s.end > s.start, 'empty span');
    cur = s.end;
  }
  assert.equal(cur, line.length, `spans do not reach EOL for ${JSON.stringify(line)}`);
}
function classesFor(line, spans, cls) { return spans.filter(s => s.cls === cls).map(s => line.slice(s.start, s.end)); }
function runDoc(text) {
  const lines = text.split('\n');
  const all = highlightDocument(text);
  assert.equal(all.length, lines.length);
  lines.forEach((l, i) => assertTiling(l, all[i]));
  return all;
}
function one(line, state) {
  const r = highlightLine(line, state ?? initialState());
  assertTiling(line, r.spans);
  return r;
}

const FIXTURE = [
  '---',
  'title: Synthetic Notes',
  'tags: alpha, beta',
  '---',
  '# A Synthetic Heading',
  '',
  'Plain prose with **bold words**, *italic words*, and `inline code` inside.',
  'A [synthetic link](https://example.invalid/page) and ![alt text](https://example.invalid/img.png).',
  'Bare https://example.invalid/bare and <https://example.invalid/auto> links.',
  '- first item',
  '- [ ] an open task',
  '- [x] a finished task',
  '1. numbered item',
  '> a quoted line',
  '>> nested quote',
  '| Name | Value |',
  '| --- | --- |',
  '| alpha | 42 |',
  '```js',
  '# not a heading',
  'const x = "**not bold**";',
  '```',
  'After the fence, **bold again**.',
  '---',
  'Setext Title',
  '===',
  'snake_case_words stay plain, a * b is not emphasis.',
].join('\n');

test('paint law: tiling + concatenation on every fixture line', () => { runDoc(FIXTURE); });

test('paint law: tiling on assorted single lines', () => {
  const lines = ['', ' ', '#', '# ', '#x not heading', '###### deep', '####### too deep', '***', '___', '---', '===', '- ', '* item', '+ item', '99. item', '3) item', '> ', '>', '`unclosed', '``code ` inside`` end', '**unclosed', '[text] no dest', '[a](b', 'a | b', '\\* escaped', 'Title ##', '## Title ##', 'x'.repeat(500)];
  for (const l of lines) one(l);
});

test('ATX heading: marker md-mark, text md-h', () => {
  const r = one('## Hello World');
  assert.deepEqual(classesFor('## Hello World', r.spans, 'md-mark'), ['##']);
  assert.ok(classesFor('## Hello World', r.spans, 'md-h').join('').includes('Hello World'));
  const c = one('## Title ##');
  assert.deepEqual(classesFor('## Title ##', c.spans, 'md-mark'), ['##', '##']);
});

test('inline: code md-code, bold/italic md-em, link text md-em + URL md-url', () => {
  const line = 'Use `code` and **bold** and *soft* and [lab](https://example.invalid/x).';
  const r = one(line);
  assert.deepEqual(classesFor(line, r.spans, 'md-code'), ['`code`']);
  assert.ok(classesFor(line, r.spans, 'md-em').includes('**bold**'));
  assert.ok(classesFor(line, r.spans, 'md-em').includes('*soft*'));
  assert.ok(classesFor(line, r.spans, 'md-em').includes('[lab]'));
  assert.deepEqual(classesFor(line, r.spans, 'md-url'), ['(https://example.invalid/x)']);
});

test('image: alt md-em, URL md-url', () => {
  const line = '![alt words](https://example.invalid/i.png)';
  const r = one(line);
  assert.ok(classesFor(line, r.spans, 'md-em').includes('![alt words]'));
  assert.deepEqual(classesFor(line, r.spans, 'md-url'), ['(https://example.invalid/i.png)']);
});

test('lists: bullet md-li, task box md-mark', () => {
  const a = one('- [ ] open task');
  assert.deepEqual(classesFor('- [ ] open task', a.spans, 'md-li'), ['-']);
  assert.deepEqual(classesFor('- [ ] open task', a.spans, 'md-mark'), ['[ ]']);
  const b = one('2. numbered');
  assert.deepEqual(classesFor('2. numbered', b.spans, 'md-li'), ['2.']);
});

test('blockquote marker and table pipes are md-mark', () => {
  const q = one('> quoted');
  assert.ok(classesFor('> quoted', q.spans, 'md-mark').join('').includes('>'));
  const line = '| a | b |';
  const t = one(line);
  assert.equal(classesFor(line, t.spans, 'md-mark').filter(x => x === '|').length, 3);
});

test('fence: state across lines; "# not a heading" inside stays md-code', () => {
  const all = runDoc(FIXTURE);
  const lines = FIXTURE.split('\n');
  const openIdx = lines.indexOf('```js');
  assert.ok(all[openIdx].every(s => s.cls === 'md-fence'));
  const hashIdx = lines.indexOf('# not a heading');
  assert.deepEqual(all[hashIdx], [{ start: 0, end: lines[hashIdx].length, cls: 'md-code' }]);
  const codeIdx = lines.indexOf('const x = "**not bold**";');
  assert.ok(all[codeIdx].every(s => s.cls === 'md-code'));
  const closeIdx = lines.indexOf('```', openIdx + 1);
  assert.ok(all[closeIdx].every(s => s.cls === 'md-fence'));
  const after = lines.indexOf('After the fence, **bold again**.');
  assert.ok(classesFor(lines[after], all[after], 'md-em').includes('**bold again**'));
});

test('fence: tilde fence, longer closing fence, unclosed fence', () => {
  let st = initialState();
  let r = highlightLine('~~~', st); st = r.state; assert.equal(st.inFence, true); assert.equal(st.fenceChar, '~');
  r = highlightLine('still code # x', st); st = r.state; assert.ok(r.spans.every(s => s.cls === 'md-code'));
  r = highlightLine('~~~~', st); st = r.state; assert.equal(st.inFence, false);
  r = highlightLine('```', initialState());
  r = highlightLine('never closed', r.state); assert.equal(r.state.inFence, true);
});

test('front matter: recognised only at the head', () => {
  const all = runDoc(FIXTURE);
  const lines = FIXTURE.split('\n');
  assert.ok(all[0].every(s => s.cls === 'md-fence'));            // opening ---
  assert.ok(all[1].every(s => s.cls === 'md-mark'));            // content dimmed
  assert.ok(all[3].every(s => s.cls === 'md-fence'));           // closing ---
  // a --- later in the document is NOT front matter
  const laterIdx = lines.lastIndexOf('---');
  assert.ok(laterIdx > 3);
  assert.ok(!all[laterIdx].some(s => s.cls === 'md-fence'));
  assert.ok(all[laterIdx].every(s => s.cls === 'md-mark' || s.cls === 'md-text'));
});

test('front matter: no opening --- on line 1 means no front matter at all', () => {
  const all = runDoc('title: nope\n---\nbody');
  assert.ok(!all.flat().some(s => s.cls === 'md-fence'));
});

test('setext underline: === and --- under prose painted md-mark', () => {
  const all = runDoc(FIXTURE);
  const lines = FIXTURE.split('\n');
  const eq = lines.indexOf('===');
  assert.ok(all[eq].some(s => s.cls === 'md-mark'));
  let st = initialState();
  let r = highlightLine('A Title', st); st = r.state; assert.equal(st.prevWasProse, true);
  r = highlightLine('---', st); assert.ok(r.spans.some(s => s.cls === 'md-mark'));
});

test('highlightLine does not mutate the input state', () => {
  const st = initialState();
  const before = { ...st };
  highlightLine('# Hi', st);
  assert.deepEqual(st, before);
});

test('highlightDocument: empty text and trailing newline', () => {
  assert.deepEqual(highlightDocument(''), [[]]);
  const all = runDoc('one\n');
  assert.equal(all.length, 2);
});
