// instruments.js — the Raw Bench's small instruments (WS-4, DESIGN §6.4/§6.5).
// Controllers built against narrow seams (editor + find/outline engines),
// all logic Node-testable without a DOM. Vanilla ES module, no dependencies.
//
// Exports:
//   FindController, GoToLineController, OutlineController
//   addNextOccurrence(editor, findAll)          — Ctrl+D
//   toggleComment(editor)                       — <!-- --> line toggle (§6.4)
//   toggleAutoClose(editor)                     — flip the auto-close switch
//   attachInstruments(editor, deps)             — bundle + key/insert wiring:
//     wraps editor.handleKey (Ctrl+D, pair Backspace) and editor.insertText
//     (auto-close pairs / step-over) WITHOUT touching the editor's core
//     loop. Returns { find, goTo, outline, wrap, toggleAutoClose,
//     toggleComment, addNextOccurrence, autoCloseEnabled }.
//     `wrap` is plain boolean state for the frame to read (soft wrap is a
//     view concern; no logic lives here).

import { findAll as engineFindAll, replaceAll as engineReplaceAll } from './find.js';
import { parseHeadings as engineParseHeadings, buildTree as engineBuildTree } from './outline.js';

const WORD_CHAR = /[A-Za-z0-9_]/;
const PAIRS = { '(': ')', '[': ']', '{': '}', '"': '"', '`': '`' };
const CLOSERS = new Set([')', ']', '}', '"', '`']);

function driveCaret(editor) {
  // Move the viewport after a programmatic selection change. The editor's
  // own caret-move path sets its follow flag; reuse it when present.
  if (typeof editor._afterCaretMove === 'function') editor._afterCaretMove();
  else if (typeof editor.render === 'function') editor.render();
}
function driveEdit(editor, line) {
  if (typeof editor._afterModelChange === 'function') editor._afterModelChange(line ?? 0);
  else if (typeof editor.render === 'function') editor.render();
}
function selRange(sel) {
  return { lo: Math.min(sel.anchor, sel.focus), hi: Math.max(sel.anchor, sel.focus) };
}

// ---------------------------------------------------------------- Find ----
export class FindController {
  // deps: { editor, find } where `find` is either the findAll function or
  // an object { findAll, replaceAll }; deps.findAll / deps.replaceAll are
  // also accepted directly. Defaults are find.js's engines.
  constructor({ editor, find, findAll, replaceAll } = {}) {
    if (!editor || !editor.model) throw new TypeError('FindController: an editor with a model is required');
    this.editor = editor;
    this._findAll = findAll || (typeof find === 'function' ? find : find && find.findAll) || engineFindAll;
    this._replaceAll = replaceAll || (find && typeof find === 'object' ? find.replaceAll : null) || engineReplaceAll;
    this.query = '';
    this.opts = { regex: false, caseSensitive: false, wholeWord: false };
    this.matches = [];
    this.currentIndex = -1;
    this.error = null;
  }
  // Recompute matches from the current document. Validates first: when the
  // query is an invalid regex, `error` carries the message, matches are
  // empty, and every replace flow refuses to run (find slice's ruling).
  setQuery(query, opts) {
    this.query = query == null ? '' : String(query);
    if (opts) this.opts = { ...this.opts, ...opts };
    const { matches, error } = this._findAll(this.editor.model.text, this.query, this.opts);
    this.error = error;
    this.matches = error ? [] : matches;
    this.currentIndex = this.matches.length > 0 ? 0 : -1;
    return { matches: this.matches, error: this.error };
  }
  refresh() { return this.setQuery(this.query, this.opts); }
  // §6.4 wording: "7 of 23"; "No matches" when the (valid) query hits
  // nothing; the error string itself when the query is invalid.
  countWord() {
    if (this.error) return this.error;
    if (this.matches.length === 0) return 'No matches';
    return `${this.currentIndex + 1} of ${this.matches.length}`;
  }
  _selectCurrent() {
    const m = this.matches[this.currentIndex];
    if (!m) return false;
    this.editor.selections = [{ anchor: m.start, focus: m.end }];
    driveCaret(this.editor);
    return true;
  }
  next() {
    if (this.matches.length === 0) return false;
    this.currentIndex = (this.currentIndex + 1) % this.matches.length;
    return this._selectCurrent();
  }
  prev() {
    if (this.matches.length === 0) return false;
    this.currentIndex = (this.currentIndex - 1 + this.matches.length) % this.matches.length;
    return this._selectCurrent();
  }
  _expandReplacement(replacement, matchedText) {
    const rep = replacement == null ? '' : String(replacement);
    if (!this.opts.regex) return rep;
    let groups = [];
    try {
      const flags = this.opts.caseSensitive ? '' : 'i';
      const m = new RegExp(`^(?:${this.query})$`, flags).exec(matchedText);
      if (m) groups = m.slice(1);
    } catch { groups = []; }
    return rep.replace(/\$([$&]|\d)/g, (whole, token) => {
      if (token === '$') return '$';
      if (token === '&') return matchedText;
      const n = Number(token);
      if (n >= 1 && n <= 9 && n <= groups.length) return groups[n - 1] ?? '';
      return whole;
    });
  }
  // Replace the current match through the model (via the editor seam),
  // then re-find and land on the next match.
  replaceCurrent(replacement) {
    if (this.error) return { ok: false, count: 0, error: this.error };
    if (this.matches.length === 0 || this.currentIndex < 0) return { ok: false, count: 0, error: null };
    const idx = this.currentIndex;
    const match = this.matches[idx];
    const text = this.editor.model.text;
    const expanded = this._expandReplacement(replacement, text.slice(match.start, match.end));
    const line = this.editor.model.offsetToLineCol(match.start).line;
    const apply = () => this.editor.model.applyEdit({ start: match.start, end: match.end, insert: expanded });
    if (typeof this.editor.model.transact === 'function') this.editor.model.transact(apply); else apply();
    const caret = match.start + expanded.length;
    this.editor.selections = [{ anchor: caret, focus: caret }];
    driveEdit(this.editor, line);
    this.refresh();
    if (this.matches.length > 0) {
      this.currentIndex = Math.min(idx, this.matches.length - 1);
      // The match now sitting at idx is the one that followed the replaced
      // one; when the replacement was the last match, stay on the new last.
      this._selectCurrent();
    }
    return { ok: true, count: 1, error: null };
  }
  // Replace every match as ONE transact: one Ctrl+Z undoes the whole sweep.
  replaceAllInDocument(replacement) {
    if (this.error) return { ok: false, count: 0, error: this.error };
    // Validate against the live text before touching the model.
    const probe = this._findAll(this.editor.model.text, this.query, this.opts);
    if (probe.error) { this.error = probe.error; this.matches = []; this.currentIndex = -1; return { ok: false, count: 0, error: probe.error }; }
    const { text: newText, count } = this._replaceAll(this.editor.model.text, this.query, this.opts, replacement == null ? '' : String(replacement));
    if (count === 0) { this.refresh(); return { ok: true, count: 0, error: null }; }
    const oldText = this.editor.model.text;
    const apply = () => this.editor.model.applyEdit({ start: 0, end: oldText.length, insert: newText });
    if (typeof this.editor.model.transact === 'function') this.editor.model.transact(apply); else apply();
    this.editor.selections = [{ anchor: 0, focus: 0 }];
    driveEdit(this.editor, 0);
    this.refresh();
    return { ok: true, count, error: null };
  }
}

// ------------------------------------------------------------ Go to line ----
export class GoToLineController {
  constructor({ editor } = {}) {
    if (!editor || !editor.model) throw new TypeError('GoToLineController: an editor with a model is required');
    this.editor = editor;
  }
  // 1-based human input; clamps into [1, lineCount]; caret to the line's
  // start, viewport follows. Non-numeric input is an honest {ok:false},
  // never a throw.
  goTo(lineHuman) {
    let n;
    if (typeof lineHuman === 'number') n = lineHuman;
    else if (typeof lineHuman === 'string' && lineHuman.trim() !== '') n = Number(lineHuman.trim());
    else n = NaN;
    if (!Number.isFinite(n) || !Number.isInteger(n)) {
      return { ok: false, error: `Not a line number: ${String(lineHuman)}` };
    }
    const lineCount = this.editor.model.lineCount;
    const line1 = Math.max(1, Math.min(lineCount, n));
    const offset = this.editor.model.lineStart(line1 - 1);
    this.editor.selections = [{ anchor: offset, focus: offset }];
    driveCaret(this.editor);
    return { ok: true, line: line1 };
  }
}

// --------------------------------------------------------------- Outline ----
export class OutlineController {
  // deps: { editor, outline } where outline is { parseHeadings, buildTree }
  // (either function may also be passed directly as deps.parseHeadings /
  // deps.buildTree). Defaults are outline.js's functions.
  constructor({ editor, outline, parseHeadings, buildTree } = {}) {
    if (!editor || !editor.model) throw new TypeError('OutlineController: an editor with a model is required');
    this.editor = editor;
    this._parseHeadings = parseHeadings || (outline && outline.parseHeadings) || engineParseHeadings;
    this._buildTree = buildTree || (outline && outline.buildTree) || engineBuildTree;
    this.headings = [];
    this.refresh();
  }
  refresh() {
    this.headings = this._parseHeadings(this.editor.model.text);
    return this.headings;
  }
  tree() {
    return this._buildTree(this._parseHeadings(this.editor.model.text));
  }
  // Caret to the heading's line start; viewport follows. Raw mode here;
  // the same controller serves the fair view later.
  walkTo(heading) {
    if (!heading || !Number.isInteger(heading.line)) return { ok: false, error: 'Not a heading' };
    const line = Math.max(0, Math.min(this.editor.model.lineCount - 1, heading.line));
    const offset = this.editor.model.lineStart(line);
    this.editor.selections = [{ anchor: offset, focus: offset }];
    driveCaret(this.editor);
    return { ok: true, line };
  }
}

// --------------------------------------------------------------- Ctrl+D ----
// From the primary selection's text — or the word at the caret when the
// selection is empty — find the next occurrence after the last selection
// and add it as a selection. Returns false when no further occurrence
// exists. When the caret sits in a word with an empty selection, the first
// call selects that word (the coder-standard Ctrl+D first step).
export function addNextOccurrence(editor, findAllFn) {
  const find = typeof findAllFn === 'function' ? findAllFn : engineFindAll;
  const model = editor.model;
  const text = model.text;
  const sels = editor.selections;
  if (!sels || sels.length === 0) return false;
  const last = sels[sels.length - 1];
  const { lo, hi } = selRange(last);
  let needle;
  let opts;
  if (lo !== hi) {
    needle = text.slice(lo, hi);
    opts = { caseSensitive: true };
  } else {
    // Word at caret: expand over [A-Za-z0-9_] around the caret offset.
    let a = lo;
    let b = lo;
    while (a > 0 && WORD_CHAR.test(text[a - 1])) a--;
    while (b < text.length && WORD_CHAR.test(text[b])) b++;
    if (a === b) return false;
    needle = text.slice(a, b);
    opts = { caseSensitive: true, wholeWord: true };
    // First step: select the word at the caret itself.
    editor.selections = [...sels.slice(0, -1), { anchor: a, focus: b }];
    driveCaret(editor);
    return true;
  }
  if (needle === '') return false;
  const { matches, error } = find(text, needle, opts);
  if (error || matches.length === 0) return false;
  const taken = new Set(sels.map((s) => { const r = selRange(s); return `${r.lo}:${r.hi}`; }));
  const nextMatch = matches.find((m) => m.start > lo && !taken.has(`${m.start}:${m.end}`));
  if (!nextMatch) return false;
  editor.selections = [...sels, { anchor: nextMatch.start, focus: nextMatch.end }];
  driveCaret(editor);
  return true;
}

// ---------------------------------------------------------- Comment toggle ----
const COMMENTED_RE = /^<!--\s[\s\S]*\s-->$/;
function isCommented(lineText) {
  return lineText === '<!--  -->' || COMMENTED_RE.test(lineText);
}
// Wrap/unwrap the caret's line(s) in <!-- --> (§6.4's HTML-comment toggle).
// Lines spanned by ANY selection are affected. When every non-blank
// affected line is already commented, the toggle unwraps; otherwise it
// wraps. Blank lines are left alone. One transact: one undo. Round-trips
// byte-exactly. Returns true when the document changed.
export function toggleComment(editor) {
  const model = editor.model;
  const lineSet = new Set();
  for (const sel of editor.selections) {
    const a = model.offsetToLineCol(Math.min(sel.anchor, sel.focus)).line;
    const b = model.offsetToLineCol(Math.max(sel.anchor, sel.focus)).line;
    for (let l = a; l <= b; l++) lineSet.add(l);
  }
  const lines = [...lineSet].sort((x, y) => x - y);
  const nonBlank = lines.filter((l) => model.lineText(l).trim() !== '');
  if (nonBlank.length === 0) return false;
  const unwrap = nonBlank.every((l) => isCommented(model.lineText(l)));
  let firstLine = lines[0];
  const apply = () => {
    // Bottom-up so earlier line offsets stay true.
    for (const l of [...lines].reverse()) {
      const t = model.lineText(l);
      if (t.trim() === '') continue;
      const start = model.lineStart(l);
      const end = model.lineEnd(l);
      if (unwrap) {
        if (!isCommented(t)) continue;
        const inner = t === '<!--  -->' ? '' : t.slice(5, t.length - 4);
        model.applyEdit({ start, end, insert: inner });
      } else if (!isCommented(t)) {
        model.applyEdit({ start, end, insert: `<!-- ${t} -->` });
      }
    }
  };
  if (typeof model.transact === 'function') model.transact(apply); else apply();
  // Keep the affected lines selected (first line start -> last line end,
  // in post-edit coordinates) so toggling again hits the same lines.
  const lastLine = lines[lines.length - 1];
  const a = model.lineStart(Math.min(firstLine, model.lineCount - 1));
  const b = model.lineEnd(Math.min(lastLine, model.lineCount - 1));
  editor.selections = [{ anchor: a, focus: b }];
  driveEdit(editor, firstLine);
  return true;
}

// ------------------------------------------------------------- Auto-close ----
// Per-editor instrument state, shared by attachInstruments and the
// standalone toggleAutoClose(editor). Auto-close defaults ON and must be
// switchable OFF cleanly (§6.4).
const editorState = new WeakMap();
function stateFor(editor) {
  let st = editorState.get(editor);
  if (!st) { st = { autoClose: true, attached: false }; editorState.set(editor, st); }
  return st;
}
export function toggleAutoClose(editor) {
  const st = stateFor(editor);
  st.autoClose = !st.autoClose;
  return st.autoClose;
}

// Wrap/attach the instruments onto an editor WITHOUT editing its core
// loop: handleKey is wrapped for Ctrl+D and pair-Backspace, insertText is
// wrapped for auto-close pairs and step-over. Everything else delegates
// to the editor's original methods untouched.
export function attachInstruments(editor, deps = {}) {
  if (!editor || !editor.model) throw new TypeError('attachInstruments: an editor with a model is required');
  const st = stateFor(editor);
  const findAllFn = deps.findAll || (deps.find && typeof deps.find === 'function' ? deps.find : deps.find && deps.find.findAll) || engineFindAll;
  const find = new FindController({ editor, find: deps.find, findAll: deps.findAll, replaceAll: deps.replaceAll });
  const goTo = new GoToLineController({ editor });
  const outline = new OutlineController({ editor, outline: deps.outline, parseHeadings: deps.parseHeadings, buildTree: deps.buildTree });
  const bundle = {
    editor,
    find,
    goTo,
    goToLine: goTo,
    outline,
    wrap: false, // soft-wrap state for the frame to read; view concern only
    get autoCloseEnabled() { return st.autoClose; },
    toggleAutoClose() { return toggleAutoClose(editor); },
    toggleComment() { return toggleComment(editor); },
    addNextOccurrence() { return addNextOccurrence(editor, findAllFn); },
  };
  if (st.attached) return bundle;
  st.attached = true;

  const origInsertText = editor.insertText.bind(editor);
  const origHandleKey = editor.handleKey.bind(editor);

  editor.insertText = function instrumentedInsertText(str) {
    if (!st.autoClose || typeof str !== 'string' || str.length !== 1) return origInsertText(str);
    const model = editor.model;
    const text = model.text;
    const sels = editor.selections.map(selRange);
    // Step over an existing closing char (covers ) ] } and the quote /
    // backtick closers): every caret must sit immediately before it.
    if (CLOSERS.has(str) && sels.every((r) => r.lo === r.hi && text[r.lo] === str)) {
      editor.selections = sels.map((r) => ({ anchor: r.lo + 1, focus: r.lo + 1 }));
      driveCaret(editor);
      return;
    }
    const closer = PAIRS[str];
    if (closer === undefined) return origInsertText(str);
    if (sels.every((r) => r.lo === r.hi)) {
      // Open a pair at every caret; carets land between the pair.
      origInsertText(str + closer);
      editor.selections = editor.selections.map((s) => ({ anchor: s.focus - 1, focus: s.focus - 1 }));
      driveCaret(editor);
      return;
    }
    // Surround every non-empty selection with the pair (one transact).
    let firstLine = Infinity;
    const apply = () => {
      const order = sels.map((r, i) => i).sort((a, b) => sels[b].lo - sels[a].lo);
      for (const idx of order) {
        const r = sels[idx];
        firstLine = Math.min(firstLine, model.offsetToLineCol(r.lo).line);
        model.applyEdit({ start: r.lo, end: r.hi, insert: str + text.slice(r.lo, r.hi) + closer });
      }
    };
    if (typeof model.transact === 'function') model.transact(apply); else apply();
    let delta = 0;
    const ascending = sels.map((r, i) => i).sort((a, b) => sels[a].lo - sels[b].lo);
    const newSels = new Array(sels.length);
    for (const idx of ascending) {
      const r = sels[idx];
      const innerStart = r.lo + delta + str.length;
      newSels[idx] = { anchor: innerStart, focus: innerStart + (r.hi - r.lo) };
      delta += str.length + closer.length;
    }
    editor.selections = newSels;
    driveEdit(editor, firstLine === Infinity ? 0 : firstLine);
  };

  editor.handleKey = function instrumentedHandleKey(ev = {}) {
    const ctrl = !!(ev.ctrlKey || ev.metaKey);
    if (ctrl && !ev.altKey && typeof ev.key === 'string' && ev.key.toLowerCase() === 'd') {
      addNextOccurrence(editor, findAllFn);
      return { preventDefault: true };
    }
    if (st.autoClose && ev.key === 'Backspace' && !ctrl && !ev.altKey) {
      // Backspace between a pair deletes both sides of the pair.
      const model = editor.model;
      const text = model.text;
      const sels = editor.selections.map(selRange);
      const allPaired = sels.length > 0 && sels.every((r) =>
        r.lo === r.hi && r.lo > 0 && PAIRS[text[r.lo - 1]] !== undefined && PAIRS[text[r.lo - 1]] === text[r.lo]);
      if (allPaired) {
        let firstLine = Infinity;
        const apply = () => {
          const order = sels.map((r, i) => i).sort((a, b) => sels[b].lo - sels[a].lo);
          for (const idx of order) {
            const r = sels[idx];
            firstLine = Math.min(firstLine, model.offsetToLineCol(r.lo).line);
            model.applyEdit({ start: r.lo - 1, end: r.lo + 1, insert: '' });
          }
        };
        if (typeof model.transact === 'function') model.transact(apply); else apply();
        let delta = 0;
        const ascending = sels.map((r, i) => i).sort((a, b) => sels[a].lo - sels[b].lo);
        const newSels = new Array(sels.length);
        for (const idx of ascending) {
          const caret = sels[idx].lo - 1 + delta;
          newSels[idx] = { anchor: caret, focus: caret };
          delta -= 2;
        }
        editor.selections = newSels;
        driveEdit(editor, firstLine === Infinity ? 0 : firstLine);
        return { preventDefault: true };
      }
    }
    return origHandleKey(ev);
  };

  return bundle;
}
