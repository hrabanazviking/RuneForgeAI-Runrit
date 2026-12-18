// fairview.js — the Raw Bench's real Fair view (JS-WIRING, Rúnrit).
//
// Wires WS-5's fair view into the WS-4 bench frame: parse.js renders the
// CURRENT bench text through render.js (with plugins.js's built-in
// plugins and createRenderContext), toggle.js owns the Raw<->Fair switch
// through its narrow host adapter (SUPERVISION/WS-5: toggle binds to a
// host adapter — getMode/applyMode/getCursorLine/setCursorLine/
// getTopLine/scrollToLine/getTopBlockIndex/scrollToBlock), taskbox.js's
// one sanctioned edit writes task checks back into the bench model's
// source text, and a click on a block's ᚱ anchor crosses back to Raw at
// that block's source line.
//
// The blocks array handed to toggle.js is MUTATED IN PLACE on every
// re-render, so the one toggle instance always anchors against the
// current document. Vanilla ES module, no dependencies.

import { parseDocument } from '../fairview/parse.js';
import { renderDocument } from '../fairview/render.js';
import { registerBuiltinPlugins, createRenderContext } from '../fairview/plugins.js';
import { flattenBlocks, blockIndexAtLine } from '../fairview/anchors.js';
import { createModeToggle } from '../fairview/toggle.js';
import { bindTaskBoxes } from '../fairview/taskbox.js';

// The frame's host adapter over the bench model + editor + view.
// deps: { model, editor, view, applyMode(mode), getTopLine(), scrollToLine(n) }
export function createBenchHostAdapter(deps) {
  const { model, editor } = deps;
  let mode = 'raw';
  let topBlockIndex = 0;
  return {
    getMode() { return mode; },
    applyMode(next) { mode = next; if (typeof deps.applyMode === 'function') deps.applyMode(next); },
    getCursorLine() { if (typeof deps.onBeforeLanding === 'function') deps.onBeforeLanding(); return model.offsetToLineCol(editor.caretOffset).line + 1; },
    setCursorLine(n) {
      const line = Math.max(0, Math.min(model.lineCount - 1, (n | 0) - 1));
      const off = model.lineStart(line);
      editor.selections = [{ anchor: off, focus: off }];
      if (typeof editor._afterCaretMove === 'function') editor._afterCaretMove(); else if (typeof editor.render === 'function') editor.render();
    },
    getTopLine() { if (typeof deps.onBeforeLanding === 'function') deps.onBeforeLanding(); return typeof deps.getTopLine === 'function' ? deps.getTopLine() : 1; },
    scrollToLine(n) { if (typeof deps.scrollToLine === 'function') deps.scrollToLine(n); },
    getTopBlockIndex() { return topBlockIndex; },
    scrollToBlock(i) { topBlockIndex = i; if (typeof deps.scrollToBlock === 'function') deps.scrollToBlock(i); },
    _setTopBlockIndex(i) { topBlockIndex = i; },
    _getModeRef() { return mode; },
  };
}

export function createFrameFairView(deps) {
  const { model, editor, toggleEl, rawEl, fairEl, doc } = deps;
  registerBuiltinPlugins();
  const blocks = []; // mutated in place; toggle.js holds this reference
  let topBlockIndex = 0;

  function renderFair() {
    const parsed = parseDocument(model.text);
    const flat = flattenBlocks(parsed);
    blocks.length = 0; for (const b of flat) blocks.push(b);
    fairEl.innerHTML = renderDocument(parsed, createRenderContext({}));
    return blocks;
  }

  // onBeforeLanding re-renders before toggle.js computes a landing:
  // toggle.js's own Ctrl+E/click paths call its internal setMode, which
  // reads the cursor/top lines first — the blocks must be current then.
  const host = createBenchHostAdapter({
    model, editor,
    onBeforeLanding: () => renderFair(),
    applyMode: deps.applyMode,
    getTopLine: deps.getTopLine,
    scrollToLine: deps.scrollToLine,
    scrollToBlock(i) {
      topBlockIndex = i; host._setTopBlockIndex(i);
      if (typeof fairEl.scrollTo === 'function') { /* element-offset scroll is a browser nicety; the anchor state above is the contract */ }
      if (typeof deps.scrollToBlock === 'function') deps.scrollToBlock(i);
    },
  });

  const toggle = createModeToggle({
    toggleEl, rawEl, fairEl, blocks, host, doc,
    reducedMotion: !!deps.reducedMotion,
    ...(deps.setTimeoutFn ? { setTimeoutFn: deps.setTimeoutFn } : {}),
  });
  const innerSetMode = toggle.setMode;
  toggle.setMode = (next) => { if (next === 'fair') renderFair(); innerSetMode(next); };
  const innerToggle = toggle.toggle;
  toggle.toggle = () => { if (toggle.getMode() === 'raw') renderFair(); innerToggle(); };

  // Task boxes: the fair view's one sanctioned edit, back into the source.
  const taskboxes = bindTaskBoxes(fairEl, {
    getText: () => model.text,
    applyEdit(edit) {
      try { model.applyEdit(edit); } catch { return false; }
      if (typeof deps.onSourceEdit === 'function') deps.onSourceEdit(edit);
      return true;
    },
    noteCarved() { if (typeof deps.noteCarved === 'function') deps.noteCarved(); renderFair(); },
    onRefusal(reason) { if (typeof deps.onRefusal === 'function') deps.onRefusal(reason); },
  });

  // ᚱ anchor: click a block's anchor -> remember the block, cross to Raw;
  // toggle.js's return landing places the raw cursor on its source line.
  function onFairClick(ev) {
    const target = ev && ev.target;
    if (!target || typeof target.closest !== 'function') return;
    const anchor = target.closest('[data-goto-line]');
    if (!anchor) return;
    const line = parseInt(anchor.getAttribute('data-goto-line'), 10);
    if (!Number.isInteger(line)) return;
    const idx = blockIndexAtLine(blocks, line);
    if (idx >= 0) { toggle.notifyFairBlock(idx); host._setTopBlockIndex(idx); }
    if (typeof ev.preventDefault === 'function') ev.preventDefault();
    toggle.setMode('raw');
  }
  fairEl.addEventListener('click', onFairClick);

  return {
    toggle, host, blocks, renderFair,
    refresh() { if (toggle.getMode() === 'fair') renderFair(); },
    getMode: () => toggle.getMode(),
    setMode: (m) => toggle.setMode(m),
    destroy() { taskboxes.destroy(); if (typeof fairEl.removeEventListener === 'function') fairEl.removeEventListener('click', onFairClick); toggle.destroy(); },
  };
}
