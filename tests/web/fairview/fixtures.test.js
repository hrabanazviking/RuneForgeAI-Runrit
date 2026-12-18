// Fixture sanity for WS-5 W10 — runs standalone NOW (no fairview modules needed).
// Prints the ten toggle-test target lines for the coordinator's evidence.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
const here = dirname(fileURLToPath(import.meta.url));
const fx = (n) => readFileSync(join(here, '..', 'fixtures', 'fairview', n), 'utf8');
const linesOf = (t) => t.replace(/\n$/, '').split('\n');
// 0-based line index of the first line containing needle (TextModel line convention).
export function findLine(lines, needle) { return lines.findIndex((l) => l.includes(needle)); }
// The ten places: [label, needle-or-special, why]
export const TEN_PLACES = [
  ['first line', null, 'document start / front matter head'],
  ['heading line', '## 1. The Harbour at First Light', 'a section heading'],
  ['inside a paragraph', 'Paragraph 1 of section 1 speaks', 'prose block interior'],
  ['table row line', '| Lantern oil | 42 | Full |', 'a table body row'],
  ['inside the blockquote', '> The keeper walks the harbour wall', 'multi-line blockquote'],
  ['inside the fence', 'const tally = { oil: 42, wicks: 17 };', 'fenced js code content'],
  ['nested list item', '- Sage bundles', 'deeply nested list item'],
  ['task item', '- [ ] Mend the north gate hinge', 'unchecked task list item'],
  ['just after a blank-line gap', 'Paragraph 1 of section 10 speaks', 'first line after a blank line'],
  ['last line', null, 'document end'],
];
export function tenTargetLines(lines) {
  return TEN_PLACES.map(([label, needle, why], i) => {
    let line;
    if (i === 0) line = 0;
    else if (i === TEN_PLACES.length - 1) line = lines.length - 1;
    else line = findLine(lines, needle);
    return { label, line, why, text: lines[line] };
  });
}
test('long-doc.md: 500+ lines and every construct present', () => {
  const text = fx('long-doc.md'); const lines = linesOf(text);
  assert.ok(lines.length >= 500, `expected >=500 lines, got ${lines.length}`);
  const need = ['---', '# The Lantern', '## 12.', '### Notes on', '> The keeper walks', '```js', '```python', '| Item | Count | Note |', '|:-----|------:|:----:|', '- [x]', '- [ ]', '](store:', '](./images/', '](https://example.invalid/', '*lantern oil*', '**steady wicks**', '`tally marks`'];
  for (const n of need) assert.ok(text.includes(n), `missing construct: ${n}`);
  assert.ok((text.match(/^- \[[ x]\]/gm) || []).length >= 6, 'task list needs >=6 items');
  for (let s = 1; s <= 12; s++) assert.ok(text.includes(`## ${s}. `), `missing section ${s}`);
  const targets = tenTargetLines(lines);
  for (const t of targets) { assert.ok(t.line >= 0, `target not found: ${t.label}`); console.log(`TEN-PLACE ${t.label}: line0=${t.line} line1=${t.line + 1} why=${t.why} :: ${String(t.text).slice(0, 60)}`); }
  const gap = targets[8]; assert.equal(lines[gap.line - 1], '', 'blank-gap target must directly follow a blank line');
});
for (const name of ['corpus-roadmap.md', 'corpus-laws.md', 'corpus-saga.md']) {
  test(`${name}: book-like corpus fixture, 60-120 lines, one h1`, () => {
    const lines = linesOf(fx(name));
    assert.ok(lines.length >= 60 && lines.length <= 120, `${name} has ${lines.length} lines`);
    assert.equal(lines.filter((l) => l.startsWith('# ')).length, 1, 'exactly one h1');
    assert.ok(lines.some((l) => l.startsWith('## ')), 'has h2 sections');
  });
}
