// Tests for web/rawbench/instruments.js — WS-4 instruments slice.
// All fixtures generated in-file; synthetic only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { TextModel } from '../../web/rawbench/model.js';
import { BenchEditor } from '../../web/rawbench/editor.js';
import { findAll, replaceAll } from '../../web/rawbench/find.js';
import { parseHeadings, buildTree } from '../../web/rawbench/outline.js';
import {
  FindController, GoToLineController, OutlineController,
  addNextOccurrence, attachInstruments, toggleAutoClose, toggleComment,
} from '../../web/rawbench/instruments.js';

class FakeView {
  constructor() { this.payloads = []; this.counts = null; this.breadcrumb = null; this.caretNote = null; this.focusCalls = 0; }
  renderWindow(p) { this.payloads.push(p); }
  setCounts(c) { this.counts = c; }
  setBreadcrumb(t) { this.breadcrumb = t; }
  setCaretNote(t) { this.caretNote = t; }
  focusInput() { this.focusCalls++; }
  get last() { return this.payloads[this.payloads.length - 1]; }
}
function make(text) {
  const view = new FakeView();
  const editor = new BenchEditor({ model: new TextModel(text), view });
  return { editor, view };
}
const FIND_DOC = 'cat dog cat bird cat';

// ------------------------------------------------------------------ find ----
test('find controller: next/prev walk with wrap; editor selects the match', () => {
  const { editor } = make(FIND_DOC);
  const fc = new FindController({ editor, find: { findAll, replaceAll } });
  fc.setQuery('cat');
  assert.equal(fc.matches.length, 3);
  assert.equal(fc.error, null);
  assert.equal(fc.countWord(), '1 of 3');
  assert.equal(fc.next(), true);
  assert.equal(fc.countWord(), '2 of 3');
  assert.deepEqual(editor.selections, [{ anchor: 8, focus: 11 }]);
  assert.equal(fc.next(), true);
  assert.deepEqual(editor.selections, [{ anchor: 17, focus: 20 }]);
  assert.equal(fc.next(), true); // wraps to the first match
  assert.equal(fc.countWord(), '1 of 3');
  assert.deepEqual(editor.selections, [{ anchor: 0, focus: 3 }]);
  assert.equal(fc.prev(), true); // wraps backwards to the last match
  assert.equal(fc.countWord(), '3 of 3');
  assert.deepEqual(editor.selections, [{ anchor: 17, focus: 20 }]);
});

test('find controller: countWord wording — matches, none, invalid', () => {
  const { editor } = make(FIND_DOC);
  const fc = new FindController({ editor, find: findAll });
  fc.setQuery('zebra');
  assert.equal(fc.countWord(), 'No matches');
  assert.equal(fc.next(), false);
  fc.setQuery('([', { regex: true });
  assert.ok(fc.error, 'invalid regex surfaces an error');
  assert.equal(fc.countWord(), fc.error);
  assert.equal(fc.matches.length, 0);
});

test('find controller: invalid regex blocks replaceCurrent and replaceAllInDocument', () => {
  const { editor } = make(FIND_DOC);
  const fc = new FindController({ editor, find: { findAll, replaceAll } });
  fc.setQuery('([', { regex: true });
  const before = editor.model.text;
  const r1 = fc.replaceCurrent('dog');
  assert.equal(r1.ok, false);
  assert.equal(r1.error, fc.error);
  const r2 = fc.replaceAllInDocument('dog');
  assert.equal(r2.ok, false);
  assert.equal(r2.error, fc.error);
  assert.equal(editor.model.text, before);
});

test('find controller: replaceCurrent replaces one and lands on the next match', () => {
  const { editor } = make(FIND_DOC);
  const fc = new FindController({ editor, find: { findAll, replaceAll } });
  fc.setQuery('cat');
  const r = fc.replaceCurrent('dog');
  assert.equal(r.ok, true);
  assert.equal(r.count, 1);
  assert.equal(editor.model.text, 'dog dog cat bird cat');
  // Landed on the next remaining match.
  assert.equal(fc.countWord(), '1 of 2');
  assert.deepEqual(editor.selections, [{ anchor: 8, focus: 11 }]);
  assert.equal(editor.model.text.slice(8, 11), 'cat');
});

test('find controller: replaceAllInDocument is ONE undo unit', () => {
  const { editor } = make(FIND_DOC);
  const fc = new FindController({ editor, find: { findAll, replaceAll } });
  fc.setQuery('cat');
  const r = fc.replaceAllInDocument('dog');
  assert.equal(r.ok, true);
  assert.equal(r.count, 3);
  assert.equal(editor.model.text, 'dog dog dog bird dog');
  editor.handleKey({ key: 'z', ctrlKey: true });
  assert.equal(editor.model.text, FIND_DOC);
});

test('find controller: regex replaceAll honours $1 groups', () => {
  const { editor } = make('a1 b2 a3');
  const fc = new FindController({ editor, find: { findAll, replaceAll } });
  fc.setQuery('([a-z])(\\d)', { regex: true });
  const r = fc.replaceAllInDocument('$2$1');
  assert.equal(r.count, 3);
  assert.equal(editor.model.text, '1a 2b 3a');
});

// -------------------------------------------------------------- go-to-line ----
test('go-to-line: moves caret to line start, clamps both ends', () => {
  const { editor, view } = make('one\ntwo\nthree\nfour');
  const go = new GoToLineController({ editor });
  assert.deepEqual(go.goTo(3), { ok: true, line: 3 });
  assert.deepEqual(editor.selections, [{ anchor: 8, focus: 8 }]);
  assert.equal(view.caretNote, 'Ln 3, Col 1');
  assert.deepEqual(go.goTo(999), { ok: true, line: 4 });
  assert.equal(view.caretNote, 'Ln 4, Col 1');
  assert.deepEqual(go.goTo(0), { ok: true, line: 1 });
  assert.equal(view.caretNote, 'Ln 1, Col 1');
  assert.deepEqual(go.goTo('2'), { ok: true, line: 2 });
});

test('go-to-line: bad input returns {ok:false} and never throws or moves', () => {
  const { editor } = make('one\ntwo');
  const go = new GoToLineController({ editor });
  go.goTo(2);
  const before = editor.selections;
  for (const bad of ['abc', '', '  ', '2.5', null, undefined, NaN, {}]) {
    const r = go.goTo(bad);
    assert.equal(r.ok, false, String(bad));
    assert.ok(r.error);
  }
  assert.deepEqual(editor.selections, before);
});

// ---------------------------------------------------------------- outline ----
test('outline controller: tree shape and walkTo lands on the heading line', () => {
  const doc = ['# Top', 'body', '## API', 'more', '## Tokens', 'tail'].join('\n');
  const { editor, view } = make(doc);
  const oc = new OutlineController({ editor, outline: { parseHeadings, buildTree } });
  const tree = oc.tree();
  assert.equal(tree.length, 1);
  assert.equal(tree[0].heading.text, 'Top');
  assert.deepEqual(tree[0].children.map((c) => c.heading.text), ['API', 'Tokens']);
  const tokens = tree[0].children[1].heading;
  assert.deepEqual(oc.walkTo(tokens), { ok: true, line: 4 });
  assert.equal(editor.selections[0].focus, editor.model.lineStart(4));
  assert.equal(view.caretNote, 'Ln 5, Col 1');
  // refresh() after an edit sees the new heading
  editor.handleClick({ line: 5, col: 4 });
  editor.insertText('\n## New');
  oc.refresh();
  assert.deepEqual(oc.headings.map((h) => h.text), ['Top', 'API', 'Tokens', 'New']);
});

// ----------------------------------------------------------------- Ctrl+D ----
test('Ctrl+D: word at caret selects first, then adds occurrences until exhaustion', () => {
  const { editor } = make('foo bar foo baz foo');
  editor.handleClick({ line: 0, col: 1 }); // caret inside the first foo
  assert.equal(addNextOccurrence(editor, findAll), true);
  assert.deepEqual(editor.selections, [{ anchor: 0, focus: 3 }]);
  assert.equal(addNextOccurrence(editor, findAll), true);
  assert.deepEqual(editor.selections, [{ anchor: 0, focus: 3 }, { anchor: 8, focus: 11 }]);
  assert.equal(addNextOccurrence(editor, findAll), true);
  assert.equal(editor.selections.length, 3);
  assert.deepEqual(editor.selections[2], { anchor: 16, focus: 19 });
  assert.equal(addNextOccurrence(editor, findAll), false); // exhausted
  assert.equal(editor.selections.length, 3);
});

test('Ctrl+D: from a non-empty selection, adds the next occurrence of its text', () => {
  const { editor } = make('cat scatter cat');
  editor.selections = [{ anchor: 0, focus: 3 }];
  assert.equal(addNextOccurrence(editor, findAll), true);
  // The cat inside 'scatter' is a later occurrence of the selected text.
  assert.deepEqual(editor.selections[1], { anchor: 5, focus: 8 });
  assert.equal(addNextOccurrence(editor, findAll), true);
  assert.deepEqual(editor.selections[2], { anchor: 12, focus: 15 });
  assert.equal(addNextOccurrence(editor, findAll), false);
});

test('Ctrl+D wired through attachInstruments handleKey', () => {
  const { editor } = make('foo foo');
  attachInstruments(editor, { findAll, replaceAll, parseHeadings, buildTree });
  editor.handleClick({ line: 0, col: 0 });
  assert.deepEqual(editor.handleKey({ key: 'd', ctrlKey: true }), { preventDefault: true });
  assert.deepEqual(editor.selections, [{ anchor: 0, focus: 3 }]);
  editor.handleKey({ key: 'd', ctrlKey: true });
  assert.deepEqual(editor.selections, [{ anchor: 0, focus: 3 }, { anchor: 4, focus: 7 }]);
  // Typing then inserts at both selections (as one undo unit).
  editor.insertText('x');
  assert.equal(editor.model.text, 'x x');
  editor.handleKey({ key: 'z', ctrlKey: true });
  assert.equal(editor.model.text, 'foo foo');
});

// -------------------------------------------------------------- auto-close ----
test('auto-close: opening chars insert the pair, caret between', () => {
  const { editor } = make('');
  const bundle = attachInstruments(editor, {});
  assert.equal(bundle.autoCloseEnabled, true);
  assert.equal(bundle.wrap, false); // soft-wrap state exists for the frame
  editor.insertText('(');
  assert.equal(editor.model.text, '()');
  assert.deepEqual(editor.selections, [{ anchor: 1, focus: 1 }]);
  editor.insertText('"');
  assert.equal(editor.model.text, '("")');
  assert.deepEqual(editor.selections, [{ anchor: 2, focus: 2 }]);
});

test('auto-close: typing the closing char steps over the existing one', () => {
  const { editor } = make('');
  attachInstruments(editor, {});
  editor.insertText('[');
  assert.equal(editor.model.text, '[]');
  editor.insertText('x');
  assert.equal(editor.model.text, '[x]');
  editor.insertText(']');
  assert.equal(editor.model.text, '[x]'); // stepped over, not doubled
  assert.deepEqual(editor.selections, [{ anchor: 3, focus: 3 }]);
});

test('auto-close: Backspace between a pair deletes both', () => {
  const { editor } = make('');
  attachInstruments(editor, {});
  editor.insertText('{');
  assert.equal(editor.model.text, '{}');
  assert.deepEqual(editor.handleKey({ key: 'Backspace' }), { preventDefault: true });
  assert.equal(editor.model.text, '');
  assert.deepEqual(editor.selections, [{ anchor: 0, focus: 0 }]);
});

test('auto-close: switchable OFF cleanly (bundle toggle and standalone)', () => {
  const { editor } = make('');
  const bundle = attachInstruments(editor, {});
  assert.equal(bundle.toggleAutoClose(), false);
  editor.insertText('(');
  assert.equal(editor.model.text, '(');
  assert.deepEqual(editor.selections, [{ anchor: 1, focus: 1 }]);
  assert.equal(toggleAutoClose(editor), true); // standalone flips the same state
  assert.equal(bundle.autoCloseEnabled, true);
  editor.insertText(')'); // step-over path: next char is not ')' so it inserts
  assert.equal(editor.model.text, '()');
});

test('auto-close: opening over a selection surrounds it', () => {
  const { editor } = make('say word now');
  attachInstruments(editor, {});
  editor.selections = [{ anchor: 4, focus: 8 }];
  editor.insertText('`');
  assert.equal(editor.model.text, 'say `word` now');
  assert.deepEqual(editor.selections, [{ anchor: 5, focus: 9 }]);
});

// ----------------------------------------------------------- comment toggle ----
test('comment toggle: wraps and unwraps the caret line, byte-exact round-trip', () => {
  const original = 'alpha\nbeta\ngamma';
  const { editor } = make(original);
  editor.handleClick({ line: 1, col: 2 });
  assert.equal(toggleComment(editor), true);
  assert.equal(editor.model.text, 'alpha\n<!-- beta -->\ngamma');
  assert.equal(toggleComment(editor), true);
  assert.equal(editor.model.text, original);
});

test('comment toggle: multi-line selection wraps every line; one undo restores', () => {
  const original = 'one\ntwo\nthree';
  const { editor } = make(original);
  attachInstruments(editor, {});
  editor.selections = [{ anchor: 0, focus: 7 }]; // spans lines 0 and 1
  toggleComment(editor);
  assert.equal(editor.model.text, '<!-- one -->\n<!-- two -->\nthree');
  toggleComment(editor);
  assert.equal(editor.model.text, original);
  // And via the bundle + a single undo of just the wrap:
  toggleComment(editor);
  editor.handleKey({ key: 'z', ctrlKey: true });
  assert.equal(editor.model.text, original);
});
