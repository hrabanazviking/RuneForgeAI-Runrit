import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { TextModel } from '../../web/rawbench/model.js';
import { BenchEditor } from '../../web/rawbench/editor.js';

class FakeView {
  constructor() { this.payloads = []; this.counts = null; this.breadcrumb = null; this.caretNote = null; this.focusCalls = 0; }
  renderWindow(p) { this.payloads.push(p); }
  setCounts(c) { this.counts = c; }
  setBreadcrumb(t) { this.breadcrumb = t; }
  setCaretNote(t) { this.caretNote = t; }
  focusInput() { this.focusCalls++; }
  get last() { return this.payloads[this.payloads.length - 1]; }
}
const hash = (s) => createHash('sha256').update(s).digest('hex');
function make(text, opts = {}) {
  const view = new FakeView();
  const edits = [];
  const editor = new BenchEditor({ model: new TextModel(text), view, onEdit: (t) => edits.push(t), ...opts });
  return { editor, view, edits };
}
function doc300() {
  const lines = Array.from({ length: 300 }, (_, i) => `body line ${i} words here`);
  lines[0] = '# Top';
  lines[10] = '## API';
  lines[20] = '## Tokens';
  return lines.join('\n');
}

test('open 300-line fixture: bounded window, numbers/spans, counts, breadcrumb', () => {
  const { editor, view } = make(doc300());
  editor.setViewport({ firstLine: 0, lineCount: 30 });
  const p = view.last;
  assert.ok(p.lines.length <= 30 + 40, `window ${p.lines.length} <= viewport+buffer`);
  assert.equal(p.firstLine, 0);
  assert.equal(p.lines[0].n, 0);
  assert.equal(p.lines[0].text, '# Top');
  assert.ok(p.lines[0].spans.length > 0);
  // spans tile the line exactly (paint never alters text)
  for (const l of p.lines) assert.equal(l.spans.map(s => l.text.slice(s.start, s.end)).join(''), l.text);
  assert.equal(p.counts.lines, 300);
  assert.ok(p.counts.words > 0 && p.counts.proseWords > 0);
  assert.deepEqual(view.counts, p.counts);
  editor.handleClick({ line: 25, col: 2 });
  assert.equal(view.last.breadcrumb, 'Top › Tokens');
  assert.equal(view.breadcrumb, 'Top › Tokens');
  assert.equal(view.caretNote, 'Ln 26, Col 3');
  assert.equal(view.last.cursorLine, 25);
});

test('typing script produces exact text; undo returns byte-exact original', () => {
  const original = 'hello\nworld\n';
  const { editor, edits } = make(original);
  const h0 = hash(editor.model.text);
  editor.handleClick({ line: 1, col: 5 });
  editor.handleKey({ key: 'Enter' });
  editor.insertText('cruel');
  editor.handleKey({ key: 'Tab' });
  editor.insertText('!');
  editor.handleKey({ key: 'Backspace' });
  assert.equal(editor.model.text, 'hello\nworld\ncruel  \n');
  assert.ok(edits.length >= 4);
  assert.equal(edits[edits.length - 1], editor.model.text);
  // one model history, driven through Ctrl+Z: 5 edits were made above
  for (let i = 0; i < 5; i++) editor.handleKey({ key: 'z', ctrlKey: true });
  assert.equal(editor.model.text, original);
  assert.equal(hash(editor.model.text), h0);
});

test('Ctrl+Z / Ctrl+Shift+Z through the model', () => {
  const { editor } = make('abc');
  editor.handleClick({ line: 0, col: 3 });
  editor.insertText('d');
  assert.equal(editor.model.text, 'abcd');
  assert.deepEqual(editor.handleKey({ key: 'z', ctrlKey: true }), { preventDefault: true });
  assert.equal(editor.model.text, 'abc');
  assert.deepEqual(editor.handleKey({ key: 'Z', ctrlKey: true, shiftKey: true }), { preventDefault: true });
  assert.equal(editor.model.text, 'abcd');
  editor.handleKey({ key: 'y', ctrlKey: true });
  assert.equal(editor.model.text, 'abcd'); // redo stack was consumed; no-op, no throw
});

test('caret clamping: clicks beyond line end and arrows at edges never throw', () => {
  const { editor, view } = make('ab\ncde');
  editor.handleClick({ line: 999, col: 999 });
  assert.equal(view.caretNote, 'Ln 2, Col 4');
  editor.handleClick({ line: -5, col: -3 });
  assert.equal(view.caretNote, 'Ln 1, Col 1');
  editor.handleKey({ key: 'ArrowLeft' });
  editor.handleKey({ key: 'ArrowUp' });
  editor.handleKey({ key: 'PageUp' });
  assert.equal(view.caretNote, 'Ln 1, Col 1');
  editor.handleClick({ line: 1, col: 3 });
  editor.handleKey({ key: 'ArrowRight' });
  editor.handleKey({ key: 'ArrowDown' });
  editor.handleKey({ key: 'PageDown' });
  editor.handleKey({ key: 'End' });
  assert.equal(view.caretNote, 'Ln 2, Col 4');
  editor.handleKey({ key: 'Home' });
  assert.equal(view.caretNote, 'Ln 2, Col 1');
});

test('deep-window paint in 10,000-line file uses checkpoints; edit invalidates', () => {
  const lines = Array.from({ length: 10000 }, (_, i) => `line ${i} plain text`);
  lines[5000] = '```';
  for (let i = 5001; i < 5010; i++) lines[i] = `code ${i} # not a heading`;
  lines[5010] = '```';
  const { editor, view } = make(lines.join('\n'));
  editor.setViewport({ firstLine: 5005, lineCount: 10 });
  let p = view.last;
  assert.ok(p.lines.length <= 10 + 40);
  const l5005 = p.lines.find(l => l.n === 5005);
  assert.ok(l5005, 'line 5005 rendered');
  assert.ok(l5005.spans.length > 0 && l5005.spans.every(s => s.cls === 'md-code'), JSON.stringify(l5005.spans));
  // Warm a far checkpoint, then edit before it: state after must change.
  editor.setViewport({ firstLine: 5200, lineCount: 10 });
  const before = view.last.lines.find(l => l.n === 5200);
  assert.ok(before.spans.every(s => s.cls !== 'md-code'));
  editor.handleClick({ line: 4999, col: 0 });
  editor.insertText('```\n');
  // Original opener at (now) 5001 closes the new fence; original content is
  // prose again and the original closing delimiter opens an unclosed fence,
  // so line 5201 (old 5200) is now inside a fence.
  editor.setViewport({ firstLine: 5201, lineCount: 10 });
  p = view.last;
  const after = p.lines.find(l => l.n === 5201);
  assert.ok(after, 'line 5201 rendered');
  assert.ok(after.spans.length > 0 && after.spans.every(s => s.cls === 'md-code'), JSON.stringify(after.spans));
});

test('multi-selection typing replaces every selection, offsets true', () => {
  const { editor } = make('aa bb cc');
  editor.selections = [{ anchor: 0, focus: 2 }, { anchor: 3, focus: 5 }];
  editor.insertText('X');
  assert.equal(editor.model.text, 'X X cc');
  assert.deepEqual(editor.selections, [{ anchor: 1, focus: 1 }, { anchor: 3, focus: 3 }]);
});

test('alt+click adds a cursor; typing inserts at both carets', () => {
  const { editor } = make('ab');
  editor.handleClick({ line: 0, col: 0 });
  editor.handleClick({ line: 0, col: 2, altKey: true });
  assert.equal(editor.selections.length, 2);
  editor.insertText('-');
  assert.equal(editor.model.text, '-ab-');
});

test('Ctrl+S fires onCarveNow exactly once and changes nothing', () => {
  let calls = 0;
  const { editor } = make('keep me', { onCarveNow: () => { calls++; } });
  const before = editor.model.text;
  assert.deepEqual(editor.handleKey({ key: 's', ctrlKey: true }), { preventDefault: true });
  assert.equal(calls, 1);
  assert.equal(editor.model.text, before);
});

test('Ctrl+A selects all; shift+arrow extends selection', () => {
  const { editor } = make('abcd\nefgh');
  editor.handleKey({ key: 'a', ctrlKey: true });
  assert.deepEqual(editor.selections, [{ anchor: 0, focus: 9 }]);
  editor.handleClick({ line: 0, col: 1 });
  editor.handleKey({ key: 'ArrowRight', shiftKey: true });
  assert.deepEqual(editor.selections, [{ anchor: 1, focus: 2 }]);
});

test('multi-selection type is ONE undo unit: single Ctrl+Z restores byte-exact prior text', () => {
  const original = 'aa bb cc dd';
  const { editor } = make(original);
  const h0 = hash(editor.model.text);
  editor.selections = [{ anchor: 0, focus: 2 }, { anchor: 3, focus: 5 }, { anchor: 6, focus: 8 }];
  editor.insertText('X');
  assert.equal(editor.model.text, 'X X X dd');
  editor.handleKey({ key: 'z', ctrlKey: true });
  assert.equal(editor.model.text, original);
  assert.equal(hash(editor.model.text), h0);
  editor.handleKey({ key: 'Z', ctrlKey: true, shiftKey: true });
  assert.equal(editor.model.text, 'X X X dd');
});
