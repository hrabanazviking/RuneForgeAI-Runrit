// framefair.test.js — JS-WIRING: WS-5's fair view inside the WS-4 frame
// (web/rawbench/fairview.js over toggle.js's host-adapter contract).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { TextModel } from '../../web/rawbench/model.js';
import { createFrameFairView } from '../../web/rawbench/fairview.js';
import { blockAtLine } from '../../web/fairview/anchors.js';

class FakeEl {
  constructor() {
    this._classes = new Set(); this._attrs = new Map(); this._listeners = new Map(); this.children = []; this.innerHTML = '';
    const c = this._classes;
    this.classList = { add: (...x) => x.forEach((v) => c.add(v)), remove: (...x) => x.forEach((v) => c.delete(v)), contains: (v) => c.has(v), toggle: (v, f) => { if (f === undefined) f = !c.has(v); f ? c.add(v) : c.delete(v); return f; } };
  }
  setAttribute(k, v) { this._attrs.set(k, String(v)); } getAttribute(k) { return this._attrs.has(k) ? this._attrs.get(k) : null; }
  addEventListener(t, fn) { (this._listeners.get(t) || this._listeners.set(t, []).get(t)).push(fn); }
  removeEventListener(t, fn) { this._listeners.set(t, (this._listeners.get(t) || []).filter((f) => f !== fn)); }
  dispatch(t, ev = {}) { ev.type = t; if (!ev.preventDefault) ev.preventDefault = () => {}; for (const fn of [...(this._listeners.get(t) || [])]) fn(ev); return ev; }
  focus() {}
  querySelectorAll(sel) { return sel === '[data-mode]' ? this.children.filter((x) => x.getAttribute('data-mode')) : []; }
}

function longDoc() {
  const parts = ['# The Long Hall', ''];
  for (let s = 1; s <= 8; s++) {
    parts.push(`## Section ${s}`, '', `Words of section ${s} stand here in a paragraph that runs on.`, '', `- [ ] task of section ${s}`, `- plain item ${s}`, '', '> A quoted line.', '', '```', `code ${s}`, '```', '');
  }
  return parts.join('\n');
}

function rig(text) {
  const model = new TextModel(text);
  const editor = { selections: [{ anchor: 0, focus: 0 }], viewport: { firstLine: 0, lineCount: 40 }, get caretOffset() { return this.selections[this.selections.length - 1].focus; }, render() {}, focus() {}, _afterCaretMove() {} };
  const toggleEl = new FakeEl();
  const rawBtn = new FakeEl(); rawBtn.setAttribute('data-mode', 'raw');
  const fairBtn = new FakeEl(); fairBtn.setAttribute('data-mode', 'fair');
  toggleEl.children = [rawBtn, fairBtn];
  const rawEl = new FakeEl(); const fairEl = new FakeEl(); fairEl.classList.add('hidden');
  const doc = new FakeEl();
  const calls = { scrollToBlock: [], scrollToLine: [], carved: 0, sourceEdits: 0 };
  const fair = createFrameFairView({ model, editor, toggleEl, rawEl, fairEl, doc, reducedMotion: true,
    applyMode() {}, getTopLine: () => editor.viewport.firstLine + 1,
    scrollToLine: (n) => { calls.scrollToLine.push(n); editor.viewport.firstLine = Math.max(0, n - 1); },
    scrollToBlock: (i) => calls.scrollToBlock.push(i),
    onSourceEdit: () => { calls.sourceEdits++; editor.render(); }, noteCarved: () => { calls.carved++; }, onRefusal: () => {} });
  return { model, editor, fair, fairEl, rawEl, doc, calls };
}
const caretLine = (r) => r.model.offsetToLineCol(r.editor.caretOffset).line + 1;
function setCaretLine(r, line1) { const off = r.model.lineStart(line1 - 1); r.editor.selections = [{ anchor: off, focus: off }]; }

test('toggle at several places in a long doc lands on the same block, and returns to its source line', () => {
  const text = longDoc(); const r = rig(text); const lines = text.split('\n');
  const targets = [];
  lines.forEach((l, i) => { if (l.startsWith('## Section') || l.startsWith('- [ ]') || l.startsWith('> ') || l === 'code 5') targets.push(i + 1); });
  assert.ok(targets.length >= 10, `targets ${targets.length}`);
  for (const line of targets) {
    setCaretLine(r, line); r.editor.viewport.firstLine = 0;
    r.fair.setMode('fair');
    assert.equal(r.fair.getMode(), 'fair', `line ${line}: mode fair`);
    assert.ok(!r.fairEl.classList.contains('hidden'), 'fair visible');
    assert.ok(r.rawEl.classList.contains('hidden'), 'raw hidden');
    const expected = blockAtLine(r.fair.blocks, line);
    assert.ok(r.calls.scrollToBlock.includes(0), 'fair scroll lands on the top block (view top was line 1)');
    r.fair.setMode('raw');
    assert.equal(r.fair.getMode(), 'raw');
    assert.equal(caretLine(r), expected.srcLine, `line ${line}: raw cursor returns to block srcLine ${expected.srcLine}, got ${caretLine(r)}`);
  }
});

test('Ctrl+E toggles Raw<->Fair from the document', () => {
  const r = rig(longDoc());
  r.doc.dispatch('keydown', { ctrlKey: true, key: 'e' });
  assert.equal(r.fair.getMode(), 'fair');
  assert.ok(r.fairEl.innerHTML.includes('<h1'), 'fair renders the document');
  r.doc.dispatch('keydown', { ctrlKey: true, key: 'E' });
  assert.equal(r.fair.getMode(), 'raw');
});

test('task-box check writes the x into the bench model source text', () => {
  const text = longDoc(); const r = rig(text);
  r.fair.setMode('fair');
  const m = /<input[^>]*class="task-box"[^>]*>/.exec(r.fairEl.innerHTML);
  assert.ok(m, 'a task box rendered');
  const line = Number(/data-src-line="(\d+)"/.exec(m[0])[1]);
  const col = Number(/data-check-col="(\d+)"/.exec(m[0])[1]);
  const before = r.model.text.split('\n')[line - 1];
  assert.ok(before.includes('[ ]'), `source line is an open task: ${before}`);
  const input = { checked: true, classList: { contains: (c) => c === 'task-box' }, getAttribute: (k) => (k === 'data-src-line' ? String(line) : String(col)) };
  r.fairEl.dispatch('change', { target: input });
  const after = r.model.text.split('\n')[line - 1];
  assert.ok(after.includes('[x]'), `source line now checked: ${after}`);
  assert.equal(r.calls.carved, 1, 'the carve was noted');
  assert.equal(r.calls.sourceEdits, 1, 'the edit flowed through the frame seam');
});

test('the ᚱ anchor click crosses back to raw at the source line', () => {
  const text = longDoc(); const r = rig(text);
  r.fair.setMode('fair');
  const lines = text.split('\n'); const target = lines.findIndex((l) => l.startsWith('## Section 6')) + 1;
  const anchor = { getAttribute: (k) => (k === 'data-goto-line' ? String(target) : null) };
  const targetEl = { closest: (sel) => (sel === '[data-goto-line]' ? anchor : null) };
  r.fairEl.dispatch('click', { target: targetEl });
  assert.equal(r.fair.getMode(), 'raw');
  assert.equal(caretLine(r), target, `cursor on source line ${target}, got ${caretLine(r)}`);
});
