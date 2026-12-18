// powerwalk.test.js — WS-4 Power Walk harness (module-level half).
//
// FEATURE-MAP WS-4 acceptance: "the Power Walk — a coder drives it
// keyboard-only at speed; open-touch-nothing hash test; 300-line and
// 10,000-line files both silk." This harness proves the MODULE-LEVEL half
// of that gate against BenchEditor + attachInstruments with a FakeView.
// The PAGE-LEVEL half (real page, real DOM, real key events) belongs to
// WS-11 — it is NOT proven here and must not be read as proven here.
//
// All fixtures are synthetic and generated in-file. No pointer calls in
// the Walk test at all: handleClick is rigged to throw there.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { TextModel } from '../../web/rawbench/model.js';
import { BenchEditor } from '../../web/rawbench/editor.js';
import { attachInstruments } from '../../web/rawbench/instruments.js';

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
function makeEditor(text, opts = {}) {
  const view = new FakeView();
  const edits = [];
  const editor = new BenchEditor({ model: new TextModel(text), view, onEdit: (t) => edits.push(t), ...opts });
  return { editor, view, edits };
}

// 300-line fictional lighthouse log: headings, a fence, lists, a link,
// and the word "beacon" repeated on (almost) every line for Ctrl+D.
function fixture300() {
  const lines = [];
  for (let i = 0; i < 300; i++) lines.push(`Day ${i} log: the beacon sweeps the water and the tide turns slow.`);
  lines[0] = '# Lighthouse Log';
  lines[1] = '## Keeper Notes';
  lines[2] = 'The beacon turns over the harbour.';
  lines[10] = '```';
  lines[11] = 'signal code alpha';
  lines[12] = '```';
  lines[20] = '- coil the rope';
  lines[21] = '- trim the wick';
  lines[22] = '- count the oil tins';
  lines[30] = 'See the [harbour chart](https://example.invalid/chart) for the shoals.';
  lines[40] = 'The store ledger is balanced at dusk.';
  lines[41] = 'The spare lens is wrapped in wool.';
  lines[50] = '## Section 1';
  lines[100] = '## Section 2';
  lines[150] = '## Section 3';
  lines[200] = '## Section 4';
  lines[250] = '## Section 5';
  return lines.join('\n');
}

function fixture10000() {
  const lines = Array.from({ length: 10000 }, (_, i) =>
    i % 100 === 0 ? `## Heading ${i}` : `Line ${i} holds the beacon watch and the tide table.`);
  lines[5000] = '```';
  for (let i = 5001; i < 5010; i++) lines[i] = `code ${i} # not a heading`;
  lines[5010] = '```';
  return lines.join('\n');
}

// ------------------------------------------------------------- the Walk ----
test('Power Walk: keyboard-only drive over the 300-line lighthouse log, then hash-exact undo home', () => {
  const fixture = fixture300();
  const h0 = hash(fixture);
  let carveCalls = 0;
  const { editor, edits } = makeEditor(fixture, { onCarveNow: () => { carveCalls++; } });
  let pointerCalls = 0;
  editor.handleClick = () => { pointerCalls++; throw new Error('pointer used in the Power Walk'); };
  const bundle = attachInstruments(editor, {});

  let steps = 0;
  const key = (ev) => { steps++; return editor.handleKey(ev); };
  const type = (s) => { for (const ch of s) key({ key: ch }); };
  const go = (n) => { steps++; return bundle.goTo.goTo(n); };

  // Expected text, tracked INDEPENDENTLY: plain string/line surgery on the
  // fixture only — never by re-running editor logic.
  let exp = fixture;
  const expLines = () => exp.split('\n');
  const expLineOf = (sub) => {
    const i = expLines().findIndex((l) => l.includes(sub));
    assert.ok(i >= 0, `expected line containing: ${sub}`);
    return i;
  };
  const expAppend = (idx, suffix) => { const ls = expLines(); ls[idx] += suffix; exp = ls.join('\n'); };
  const checkpoint = () => assert.equal(editor.model.text, exp);

  // 1) Title: End + typed suffix.
  go(1); key({ key: 'End' }); type(' - Winter Watch');
  expAppend(0, ' - Winter Watch'); checkpoint();

  // 2) Enter + a new log line under the title.
  key({ key: 'Enter' }); type('Kept by the night watch.');
  { const ls = expLines(); ls.splice(1, 0, 'Kept by the night watch.'); exp = ls.join('\n'); }
  checkpoint();

  // 3) Pure navigation burst (no text change).
  key({ key: 'ArrowDown' }); key({ key: 'ArrowDown' }); key({ key: 'ArrowDown' });
  key({ key: 'ArrowUp' }); key({ key: 'Home' }); key({ key: 'End' });
  key({ key: 'PageDown' }); key({ key: 'PageUp' }); checkpoint();

  // 4) Keeper Notes: append, then a Backspace burst bites the tail off.
  const kn = expLineOf('## Keeper Notes');
  go(kn + 1); key({ key: 'End' }); type(' - revised');
  expAppend(kn, ' - revised'); checkpoint();
  key({ key: 'Backspace' }); key({ key: 'Backspace' }); key({ key: 'Backspace' });
  { const ls = expLines(); ls[kn] = ls[kn].slice(0, -3); exp = ls.join('\n'); }
  checkpoint();

  // 5) Tab indents a list line.
  const li = expLineOf('- coil the rope');
  go(li + 1); key({ key: 'Home' }); key({ key: 'Tab' });
  { const ls = expLines(); ls[li] = '  ' + ls[li]; exp = ls.join('\n'); }
  checkpoint();

  // 6) Ctrl+D multi-cursor on the repeated word "beacon": select the word
  // at the caret, add the next two occurrences, type over all three.
  const sp = expLineOf('The beacon turns');
  go(sp + 1); key({ key: 'Home' });
  key({ key: 'ArrowRight' }); key({ key: 'ArrowRight' }); key({ key: 'ArrowRight' }); key({ key: 'ArrowRight' });
  key({ key: 'd', ctrlKey: true });
  key({ key: 'd', ctrlKey: true });
  key({ key: 'd', ctrlKey: true });
  assert.equal(editor.selections.length, 3);
  {
    const lineStart = sp === 0 ? 0 : expLines().slice(0, sp).join('\n').length + 1;
    const i1 = exp.indexOf('beacon', lineStart);
    const i2 = exp.indexOf('beacon', i1 + 6);
    const i3 = exp.indexOf('beacon', i2 + 6);
    assert.ok(i1 >= 0 && i2 > i1 && i3 > i2, 'three beacon occurrences located in expectation');
    exp = exp.slice(0, i3) + 'lantern' + exp.slice(i3 + 6);
    exp = exp.slice(0, i2) + 'lantern' + exp.slice(i2 + 6);
    exp = exp.slice(0, i1) + 'lantern' + exp.slice(i1 + 6);
  }
  steps++; editor.insertText('lantern'); checkpoint();

  // 7) Find + replace-current: first "harbour" becomes "inlet".
  steps++; bundle.find.setQuery('harbour');
  assert.equal(bundle.find.matches.length, 2);
  steps++; const rep = bundle.find.replaceCurrent('inlet');
  assert.deepEqual({ ok: rep.ok, count: rep.count }, { ok: true, count: 1 });
  { const hi = exp.indexOf('harbour'); assert.ok(hi >= 0); exp = exp.slice(0, hi) + 'inlet' + exp.slice(hi + 'harbour'.length); }
  checkpoint();

  // 8) Go-to-line 150 and mark the line checked.
  go(150); key({ key: 'End' }); type(' - checked');
  expAppend(149, ' - checked'); checkpoint();

  // 9) Outline walk to Section 3 and mark it reviewed.
  steps++; bundle.outline.refresh();
  const hdg = bundle.outline.headings.find((h) => h.text === 'Section 3');
  assert.ok(hdg, 'Section 3 heading present in outline');
  steps++; assert.equal(bundle.outline.walkTo(hdg).ok, true);
  key({ key: 'End' }); type(' - reviewed');
  expAppend(expLineOf('## Section 3'), ' - reviewed'); checkpoint();

  // 10) Comment toggle: one line stays commented; another toggles on+off.
  const cA = expLineOf('The store ledger is balanced at dusk.');
  go(cA + 1); steps++; assert.equal(bundle.toggleComment(), true);
  { const ls = expLines(); ls[cA] = `<!-- ${ls[cA]} -->`; exp = ls.join('\n'); }
  checkpoint();
  const cB = expLineOf('The spare lens is wrapped in wool.');
  go(cB + 1); steps++; assert.equal(bundle.toggleComment(), true);
  steps++; assert.equal(bundle.toggleComment(), true);
  checkpoint(); // on+off is byte-exact, expectation unchanged

  // 11) Ctrl+S: carve-now fires exactly once, text untouched.
  const beforeSave = editor.model.text;
  key({ key: 's', ctrlKey: true });
  assert.equal(carveCalls, 1);
  assert.equal(editor.model.text, beforeSave); checkpoint();

  // 12) Undo/redo burst around a single-unit insert.
  const snap = exp;
  const kn2 = expLineOf('## Keeper Notes');
  go(kn2 + 1); key({ key: 'End' });
  steps++; editor.insertText(' XYZ');
  expAppend(kn2, ' XYZ'); const withXYZ = exp; checkpoint();
  key({ key: 'z', ctrlKey: true });
  exp = snap; checkpoint();
  key({ key: 'Z', ctrlKey: true, shiftKey: true });
  exp = withXYZ; checkpoint();
  key({ key: 'z', ctrlKey: true });
  exp = snap; checkpoint();

  // 13) Select-all then collapse — navigation only.
  key({ key: 'a', ctrlKey: true }); key({ key: 'ArrowLeft' }); checkpoint();

  // 14) Final entry appended at end-of-file.
  go(expLines().length); key({ key: 'End' }); key({ key: 'Enter' });
  type('Final entry: all quiet at dawn.');
  { const ls = expLines(); ls.push('Final entry: all quiet at dawn.'); exp = ls.join('\n'); }
  checkpoint();

  assert.ok(steps >= 40, `chord walk steps ${steps} >= 40`);
  assert.equal(pointerCalls, 0);
  assert.ok(edits.length > 0, 'onEdit fired during the walk');
  assert.equal(editor.model.text, exp);

  // The hash test through the whole stack: undo until the model says
  // nothing is left (model.undo() === false is the canUndo exhaustion
  // signal — TextModel exposes no canUndo getter), then the bytes must
  // be the fixture's bytes, hash for hash.
  let guard = 0;
  while (editor.model.undo()) { guard++; assert.ok(guard < 10000, 'undo loop bounded'); }
  editor.render();
  assert.equal(editor.model.text, fixture);
  assert.equal(hash(editor.model.text), h0);
});

// ------------------------------------------------- open-touch-nothing ----
test('open-touch-nothing: caret travel and renders leave the bytes and onEdit untouched', () => {
  const fixture = fixture300();
  const { editor, view, edits } = makeEditor(fixture);
  const bundle = attachInstruments(editor, {});
  editor.render();
  keyTravel(editor, bundle);
  assert.strictEqual(editor.model.text, fixture);
  assert.equal(hash(editor.model.text), hash(fixture));
  assert.equal(edits.length, 0, 'onEdit never fired');
  assert.ok(view.payloads.length > 1, 'renders happened during travel');
  function keyTravel(ed, b) {
    ed.handleKey({ key: 'ArrowDown' }); ed.handleKey({ key: 'ArrowDown' });
    ed.handleKey({ key: 'ArrowRight' }); ed.handleKey({ key: 'End' });
    ed.handleKey({ key: 'PageDown' }); ed.handleKey({ key: 'PageUp' });
    ed.handleKey({ key: 'Home' });
    b.goTo.goTo(42); b.goTo.goTo(300); b.goTo.goTo(1);
    b.outline.refresh();
    const h = b.outline.headings.find((x) => x.text === 'Section 4');
    assert.ok(h); assert.equal(b.outline.walkTo(h).ok, true);
    ed.handleKey({ key: 'ArrowUp' }); ed.handleKey({ key: 'ArrowLeft' });
  }
});

// ---------------------------------------------------------------- silk ----
test('silk: 300-line and 10,000-line files keep the same bounded window; timings printed', (t) => {
  const cases = [
    { label: '300', text: fixture300(), deepLine: 11 },
    { label: '10000', text: fixture10000(), deepLine: 5005 },
  ];
  for (const c of cases) {
    const view = new FakeView();
    const t0 = performance.now();
    const editor = new BenchEditor({ model: new TextModel(c.text), view });
    const bundle = attachInstruments(editor, {});
    const initialMs = performance.now() - t0;
    editor.setViewport({ firstLine: 0, lineCount: 50 });
    const bound = 50 + 40; // viewport + BUFFER_LINES, same for both files
    assert.ok(view.last.lines.length <= bound, `${c.label}: initial payload ${view.last.lines.length} <= ${bound}`);
    let maxPayload = view.last.lines.length;

    // 100 sequential keystrokes at end-of-file.
    bundle.goTo.goTo(editor.model.lineCount);
    editor.handleKey({ key: 'End' });
    const t1 = performance.now();
    for (let i = 0; i < 100; i++) {
      editor.handleKey({ key: 'x' });
      maxPayload = Math.max(maxPayload, view.last.lines.length);
      assert.ok(view.last.lines.length <= bound, `${c.label}: keystroke ${i} payload ${view.last.lines.length} <= ${bound}`);
    }
    const keysMs = performance.now() - t1;

    // Deep-window paint: fence-interior line renders as md-code.
    const t2 = performance.now();
    editor.setViewport({ firstLine: c.deepLine, lineCount: 10 });
    const deepMs = performance.now() - t2;
    assert.ok(view.last.lines.length <= 10 + 40, `${c.label}: deep payload bounded`);
    const deep = view.last.lines.find((l) => l.n === c.deepLine);
    assert.ok(deep, `${c.label}: line ${c.deepLine} rendered`);
    assert.ok(deep.spans.length > 0 && deep.spans.every((s) => s.cls === 'md-code'),
      `${c.label}: line ${c.deepLine} is md-code, got ${JSON.stringify(deep.spans)}`);

    console.log(`[powerwalk] silk-${c.label}: initialRenderMs=${initialMs.toFixed(2)} keystrokes100Ms=${keysMs.toFixed(2)} deepPaintMs=${deepMs.toFixed(2)} maxPayloadLines=${maxPayload} bound=${bound}`);
    if (typeof t.diagnostic === 'function') {
      t.diagnostic(`silk-${c.label}: initialRenderMs=${initialMs.toFixed(2)} keystrokes100Ms=${keysMs.toFixed(2)} deepPaintMs=${deepMs.toFixed(2)} maxPayloadLines=${maxPayload}`);
    }
    assert.ok(initialMs < 20000, `${c.label}: initial render sanity ceiling`);
    assert.ok(keysMs < 20000, `${c.label}: 100 keystrokes sanity ceiling`);
    assert.ok(deepMs < 20000, `${c.label}: deep paint sanity ceiling`);
  }
});
