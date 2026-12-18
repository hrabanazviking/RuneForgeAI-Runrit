// editor.js — BenchEditor: the Raw Bench editor core (WS-4, DESIGN §6.4).
//
// The editor core is fully drivable without a DOM. It talks to its view
// only through the narrow adapter interface documented below; Node tests
// drive it against a fake view, and the frame slice builds a real DomView
// against exactly this interface (no DomView is shipped here — see the
// task report; keeping DOM code out keeps the core testable and clean).
//
// VIEW ADAPTER INTERFACE (finalised — the frame slice builds to this):
//   view.renderWindow(payload)
//     payload = {
//       firstLine: number,            // 0-based index of payload.lines[0]
//       lines: [{ n, text, spans }],  // n is 0-based; spans are highlight.js
//                                     // spans {start, end, cls} tiling text
//       cursorLine: number,           // 0-based line of the primary caret
//                                     // (the wash)
//       selections: [{anchor, focus}],// offsets into model.text; a LIST,
//                                     // always length >= 1
//       counts: {words, lines, proseWords}, // raw numbers (outline.counts)
//       breadcrumb: string,           // heading texts joined with ' › '
//     }
//   view.setCounts(counts)     // counts = {words, lines, proseWords},
//                              // RAW NUMBERS — wording/formatting is the
//                              // frame's job (§5.3 format lives there)
//   view.setBreadcrumb(text)   // string, headings joined with ' › ' ('' if none)
//   view.setCaretNote(text)    // string, exactly `Ln X, Col Y` (1-based)
//   view.focusInput()          // ask the view to give the input surface focus
// All five methods are required on the view object.
//
// CONSTRUCTOR: new BenchEditor({ model, view, onEdit, onCarveNow, options })
//   model      — a wave-1 TextModel (model.js). The ONLY history lives in
//                the model; the editor never keeps a second undo stack.
//   view       — an object implementing the adapter interface above.
//   onEdit     — optional fn(text); fired with model.text after EVERY model
//                change (the carving seam: engine.noteEdit in the frame).
//   onCarveNow — optional fn(); fired by Ctrl+S (exactly once per chord).
//   options    — optional { tabSize = 2, insertSpaces = true }.
//
// PUBLIC API used by the frame / tests:
//   editor.selections        — live list [{anchor, focus}] (offsets)
//   editor.viewport          — {firstLine, lineCount}
//   editor.setViewport({firstLine, lineCount}) — view reports scroll state
//   editor.render()          — recompute furniture + renderWindow
//   editor.insertText(str)   — text input; replaces EVERY selection
//   editor.handleKey(ev)     — ev {key, ctrlKey, metaKey, altKey, shiftKey}
//                              // returns {preventDefault: boolean}
//   editor.handleClick({line, col, altKey}) — pointer placement (0-based
//                              // line/col); Alt+click ADDS a cursor
//   editor.focus()           — delegates to view.focusInput()
//
// Caret/selection invariant: the editor CLAMPS every line/col/offset
// before touching the model (the model throws on out-of-range; the bench
// clamps — coordinator's ruling).
//
// Windowed rendering: at most viewport.lineCount + BUFFER_LINES lines are
// ever rendered. Highlight state for a window is obtained from a checkpoint
// cache: the highlight state BEFORE every CHECKPOINT_EVERY-th line is
// snapshotted; painting a window starts from the nearest checkpoint at or
// before the window, never from line 0. Checkpoints after an edit point
// are invalidated on every model change.

import { highlightLine, initialState } from './highlight.js';
import { parseHeadings, breadcrumbForLine, counts as outlineCounts } from './outline.js';

export const BUFFER_LINES = 40;
export const CHECKPOINT_EVERY = 128;
const BUFFER_SIDE = BUFFER_LINES / 2;

export class BenchEditor {
  constructor({ model, view, onEdit, onCarveNow, options } = {}) {
    if (!model) throw new TypeError('BenchEditor: model is required');
    if (!view) throw new TypeError('BenchEditor: view is required');
    for (const m of ['renderWindow', 'setCounts', 'setBreadcrumb', 'setCaretNote', 'focusInput']) {
      if (typeof view[m] !== 'function') throw new TypeError(`BenchEditor: view.${m} must be a function`);
    }
    this.model = model;
    this.view = view;
    this.onEdit = typeof onEdit === 'function' ? onEdit : null;
    this.onCarveNow = typeof onCarveNow === 'function' ? onCarveNow : null;
    this.options = { tabSize: 2, insertSpaces: true, ...(options || {}) };
    this.viewport = { firstLine: 0, lineCount: 50 };
    this.selections = [{ anchor: 0, focus: 0 }];
    this._checkpoints = new Map(); // lineIndex -> state BEFORE that line
    this._checkpoints.set(0, initialState());
    this.render();
  }

  // ---- clamping helpers -------------------------------------------------
  _clampOffset(off) {
    if (!Number.isFinite(off)) return 0;
    return Math.max(0, Math.min(this.model.text.length, Math.trunc(off)));
  }
  _clampLineCol(line, col) {
    const l = Math.max(0, Math.min(this.model.lineCount - 1, Math.trunc(Number.isFinite(line) ? line : 0)));
    const maxCol = this.model.lineEnd(l) - this.model.lineStart(l);
    const c = Math.max(0, Math.min(maxCol, Math.trunc(Number.isFinite(col) ? col : 0)));
    return { line: l, col: c };
  }
  _offsetToClampedLineCol(off) { return this.model.offsetToLineCol(this._clampOffset(off)); }

  get primarySelection() { return this.selections[this.selections.length - 1]; }
  get caretOffset() { return this.primarySelection.focus; }
  get caretLine() { return this._offsetToClampedLineCol(this.caretOffset).line; }

  focus() { this.view.focusInput(); }

  setViewport(vp = {}) {
    const lineCount = Number.isFinite(vp.lineCount) && vp.lineCount > 0 ? Math.trunc(vp.lineCount) : this.viewport.lineCount;
    const maxFirst = Math.max(0, this.model.lineCount - 1);
    const firstLine = Number.isFinite(vp.firstLine) ? Math.max(0, Math.min(maxFirst, Math.trunc(vp.firstLine))) : this.viewport.firstLine;
    this.viewport = { firstLine, lineCount };
    this.render();
  }

  // ---- highlight checkpoint cache ---------------------------------------
  _invalidateFrom(line) {
    for (const k of [...this._checkpoints.keys()]) if (k > line) this._checkpoints.delete(k);
    if (!this._checkpoints.has(0)) this._checkpoints.set(0, initialState());
  }
  _stateBefore(targetLine) {
    // nearest checkpoint at or before targetLine
    let cpLine = 0;
    for (const k of this._checkpoints.keys()) if (k <= targetLine && k > cpLine) cpLine = k;
    let state = { ...this._checkpoints.get(cpLine) };
    for (let i = cpLine; i < targetLine; i++) {
      const r = highlightLine(this.model.lineText(i), state);
      state = r.state;
      const next = i + 1;
      if (next % CHECKPOINT_EVERY === 0 && !this._checkpoints.has(next)) this._checkpoints.set(next, { ...state });
    }
    return state;
  }

  // ---- rendering / live furniture ---------------------------------------
  render() {
    const caretLine = this.caretLine;
    // Keep the caret inside the reported viewport (scroll follows caret
    // moves that leave the window; explicit setViewport is not overridden
    // unless the caret is outside it).
    let { firstLine, lineCount } = this.viewport;
    if (caretLine < firstLine || caretLine >= firstLine + lineCount) {
      // Only adjust when the divergence came from caret movement, which
      // sets _followCaret; setViewport renders pass through untouched.
      if (this._followCaret) {
        firstLine = Math.max(0, Math.min(caretLine, Math.max(0, this.model.lineCount - lineCount)));
        if (caretLine < firstLine) firstLine = caretLine;
        this.viewport.firstLine = firstLine;
      }
    }
    this._followCaret = false;
    const start = Math.max(0, firstLine - BUFFER_SIDE);
    const end = Math.min(this.model.lineCount, firstLine + lineCount + BUFFER_SIDE);
    let state = this._stateBefore(start);
    const lines = [];
    for (let n = start; n < end; n++) {
      const text = this.model.lineText(n);
      const r = highlightLine(text, state);
      state = r.state;
      const next = n + 1;
      if (next % CHECKPOINT_EVERY === 0) this._checkpoints.set(next, { ...state });
      lines.push({ n, text, spans: r.spans });
    }
    const counts = outlineCounts(this.model.text);
    const headings = parseHeadings(this.model.text);
    const breadcrumb = breadcrumbForLine(headings, caretLine).join(' › ');
    const { col } = this._offsetToClampedLineCol(this.caretOffset);
    const payload = {
      firstLine: start,
      lines,
      cursorLine: caretLine,
      selections: this.selections.map((s) => ({ anchor: s.anchor, focus: s.focus })),
      counts,
      breadcrumb,
    };
    this.view.renderWindow(payload);
    this.view.setCounts(counts);
    this.view.setBreadcrumb(breadcrumb);
    this.view.setCaretNote(`Ln ${caretLine + 1}, Col ${col + 1}`);
    return payload;
  }

  _afterModelChange(editLine) {
    this._invalidateFrom(editLine);
    // clamp all selections into the new text
    this.selections = this.selections.map((s) => ({ anchor: this._clampOffset(s.anchor), focus: this._clampOffset(s.focus) }));
    if (this.onEdit) this.onEdit(this.model.text);
    this._followCaret = true;
    this.render();
  }

  _afterCaretMove() { this._followCaret = true; this.render(); }

  // ---- editing ------------------------------------------------------------
  // Replace every selection with `str`, applying edits bottom-up so that
  // offsets of not-yet-applied (earlier) selections stay true.
  insertText(str) {
    if (typeof str !== 'string' || str.length === 0 && this.selections.every(s => s.anchor === s.focus)) {
      if (typeof str !== 'string' || str.length === 0) return;
    }
    const sels = this.selections.map((s) => ({ lo: Math.min(s.anchor, s.focus), hi: Math.max(s.anchor, s.focus) }));
    const order = sels.map((s, i) => i).sort((a, b) => sels[b].lo - sels[a].lo);
    let firstEditLine = Infinity;
    // One multi-selection insert is ONE user action: the model's transact
    // groups every per-selection edit into a single undo unit, so one
    // Ctrl+Z restores the byte-exact prior text (WS-4 instruments slice).
    const applyAll = () => {
      for (const idx of order) {
        const { lo, hi } = sels[idx];
        firstEditLine = Math.min(firstEditLine, this.model.offsetToLineCol(lo).line);
        this.model.applyEdit({ start: lo, end: hi, insert: str });
      }
    };
    if (typeof this.model.transact === 'function') this.model.transact(applyAll);
    else applyAll();
    // New carets, ascending, with cumulative delta from earlier edits.
    let delta = 0;
    const ascending = sels.map((s, i) => i).sort((a, b) => sels[a].lo - sels[b].lo);
    const newSels = new Array(sels.length);
    for (const idx of ascending) {
      const caret = sels[idx].lo + delta + str.length;
      newSels[idx] = { anchor: caret, focus: caret };
      delta += str.length - (sels[idx].hi - sels[idx].lo);
    }
    this.selections = newSels;
    this._afterModelChange(firstEditLine === Infinity ? 0 : firstEditLine);
  }

  _deleteSelections(backward) {
    const sels = this.selections.map((s) => {
      let lo = Math.min(s.anchor, s.focus), hi = Math.max(s.anchor, s.focus);
      if (lo === hi) {
        if (backward) lo = Math.max(0, lo - 1); else hi = Math.min(this.model.text.length, hi + 1);
      }
      return { lo, hi };
    });
    if (sels.every((s) => s.lo === s.hi)) return false; // nothing deletable anywhere
    const order = sels.map((s, i) => i).sort((a, b) => sels[b].lo - sels[a].lo);
    let firstEditLine = Infinity;
    for (const idx of order) {
      const { lo, hi } = sels[idx];
      if (lo === hi) continue;
      firstEditLine = Math.min(firstEditLine, this.model.offsetToLineCol(lo).line);
      this.model.applyEdit({ start: lo, end: hi, insert: '' });
    }
    let delta = 0;
    const ascending = sels.map((s, i) => i).sort((a, b) => sels[a].lo - sels[b].lo);
    const newSels = new Array(sels.length);
    for (const idx of ascending) {
      const caret = sels[idx].lo + delta;
      newSels[idx] = { anchor: caret, focus: caret };
      delta -= (sels[idx].hi - sels[idx].lo);
    }
    this.selections = newSels.filter(Boolean);
    this._afterModelChange(firstEditLine === Infinity ? 0 : firstEditLine);
    return true;
  }

  _undo() { const line = this.caretLine; if (this.model.undo()) this._afterModelChange(line); }
  _redo() { const line = this.caretLine; if (this.model.redo()) this._afterModelChange(line); }

  // ---- pointer ------------------------------------------------------------
  handleClick({ line, col, altKey } = {}) {
    const c = this._clampLineCol(line ?? 0, col ?? 0);
    const off = this.model.lineColToOffset(c.line, c.col);
    if (altKey) this.selections = [...this.selections, { anchor: off, focus: off }];
    else this.selections = [{ anchor: off, focus: off }];
    this._afterCaretMove();
  }

  // ---- caret movement -------------------------------------------------------
  _moveCaret(move, extend) {
    this.selections = this.selections.map((sel) => {
      const focus = move(sel.focus, sel);
      return extend ? { anchor: sel.anchor, focus } : { anchor: focus, focus };
    });
    // Dedupe identical carets after a collapsing move.
    if (!extend) {
      const seen = new Set();
      this.selections = this.selections.filter((s) => { const k = s.focus; if (seen.has(k)) return false; seen.add(k); return true; });
    }
    this._afterCaretMove();
  }

  handleKey(ev = {}) {
    const key = ev.key;
    const ctrl = !!(ev.ctrlKey || ev.metaKey);
    const shift = !!ev.shiftKey;
    const no = { preventDefault: false };
    const yes = { preventDefault: true };
    if (!key) return no;
    if (ctrl && !ev.altKey) {
      const k = key.toLowerCase();
      if (k === 'z' && !shift) { this._undo(); return yes; }
      if ((k === 'z' && shift) || k === 'y') { this._redo(); return yes; }
      if (k === 's') { if (this.onCarveNow) this.onCarveNow(); return yes; }
      if (k === 'a') { this.selections = [{ anchor: 0, focus: this.model.text.length }]; this._afterCaretMove(); return yes; }
      return no;
    }
    switch (key) {
      case 'Enter': this.insertText('\n'); return yes;
      case 'Tab': this.insertText(this.options.insertSpaces ? ' '.repeat(Math.max(1, this.options.tabSize || 2)) : '\t'); return yes;
      case 'Backspace': this._deleteSelections(true); return yes;
      case 'Delete': this._deleteSelections(false); return yes;
      case 'ArrowLeft':
        this._moveCaret((off, sel) => {
          if (!shift && sel.anchor !== sel.focus) return Math.min(sel.anchor, sel.focus);
          return this._clampOffset(off - 1);
        }, shift); return yes;
      case 'ArrowRight':
        this._moveCaret((off, sel) => {
          if (!shift && sel.anchor !== sel.focus) return Math.max(sel.anchor, sel.focus);
          return this._clampOffset(off + 1);
        }, shift); return yes;
      case 'ArrowUp':
        this._moveCaret((off) => { const { line, col } = this._offsetToClampedLineCol(off); const t = this._clampLineCol(line - 1, col); return this.model.lineColToOffset(t.line, t.col); }, shift); return yes;
      case 'ArrowDown':
        this._moveCaret((off) => { const { line, col } = this._offsetToClampedLineCol(off); const t = this._clampLineCol(line + 1, col); return this.model.lineColToOffset(t.line, t.col); }, shift); return yes;
      case 'Home':
        this._moveCaret((off) => { const { line } = this._offsetToClampedLineCol(off); return this.model.lineStart(line); }, shift); return yes;
      case 'End':
        this._moveCaret((off) => { const { line } = this._offsetToClampedLineCol(off); return this.model.lineEnd(line); }, shift); return yes;
      case 'PageUp':
        this._moveCaret((off) => { const { line, col } = this._offsetToClampedLineCol(off); const t = this._clampLineCol(line - this.viewport.lineCount, col); return this.model.lineColToOffset(t.line, t.col); }, shift); return yes;
      case 'PageDown':
        this._moveCaret((off) => { const { line, col } = this._offsetToClampedLineCol(off); const t = this._clampLineCol(line + this.viewport.lineCount, col); return this.model.lineColToOffset(t.line, t.col); }, shift); return yes;
      default:
        if (key.length === 1 && !ctrl && !ev.altKey) { this.insertText(key); return yes; }
        return no;
    }
  }
}
