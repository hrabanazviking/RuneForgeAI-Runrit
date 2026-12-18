// toggle.js — Rúnrit WS-5 (The Fair View), crew W7: the Raw ⇄ Fair mode toggle.
//
// Implements DESIGN.md §6.3 exactly:
//   - A segmented stone control: two segments [ ᚱ Raw ] [ ᚠ Fair ] in a
//     role="radiogroup" container; each segment is a button with role="radio"
//     and data-mode="raw" / data-mode="fair". Arrow keys move within the
//     group (ARIA radio pattern, roving tabindex, aria-checked always
//     truthful) and Ctrl+E (or Cmd+E) toggles from anywhere in the editor.
//   - The switch is a 150 ms crossfade: the page never blanks. Mode state
//     (aria-checked, host.applyMode) changes at the START of the switch —
//     the word changes with the glasses — while the hidden-class swap and
//     the scroll/cursor landing happen at the midpoint (75 ms). Before the
//     midpoint both views are visible (fading); after it exactly one view
//     is hidden. With reducedMotion the swap is instant, with no classes.
//   - Scroll and cursor are kept BY MEANING, via source-line anchoring
//     (DESIGN §6.6): raw → fair lands on the blocks that own the raw
//     cursor line and the raw top line; fair → raw returns the cursor to
//     the remembered fair cursor block's source line and scrolls to the
//     fair view's top block's source line.
//   - While a carve is pending the toggle stays live: this module has NO
//     save coupling at all. Switching modes never waits for a save, never
//     touches the carve queue (DESIGN §6.3, §8). The queue belongs to the
//     document, not to the view.
//
// HOST ADAPTER — the proposed WS-4 integration seam (filed as
// SUPERVISION B-WS5-4). The bench/fair-view host page supplies:
//   host = {
//     getMode()          → 'raw' | 'fair'   current mode,
//     applyMode(mode)                         host applies the mode word
//                                             (toolbars, counts, chrome),
//     getCursorLine()    → 1-based raw cursor line,
//     setCursorLine(n)                        place the raw cursor,
//     getTopLine()       → first visible raw line,
//     scrollToLine(n)                         scroll raw view to a line,
//     getTopBlockIndex() → fair view's top block index,
//     scrollToBlock(i)                        scroll fair view to a block,
//   }
// This module owns only the toggle control, the crossfade, and the
// meaning-keeping landings; the host owns both views' internals.
//
// Anchoring comes from ./anchors.js (WS-5 crew W6): flattened blocks are
// entries { srcLine, srcEnd, index } and blockAtLine(blocks, line) returns
// the entry owning a 1-based source line.
//
// Vanilla ES module, zero dependencies.

import { blockAtLine } from './anchors.js';

export const FADE_MS = 150;
export const FADE_MID_MS = 75;

const MODES = ['raw', 'fair'];

export function createModeToggle({
  toggleEl,
  rawEl,
  fairEl,
  blocks,
  host,
  doc,
  reducedMotion = false,
  setTimeoutFn = setTimeout,
}) {
  if (!toggleEl || !rawEl || !fairEl || !host || !doc) {
    throw new TypeError('createModeToggle: toggleEl, rawEl, fairEl, host and doc are required');
  }
  const blockList = Array.isArray(blocks) ? blocks : [];

  // The two radio segments, in DOM order.
  let buttons;
  if (typeof toggleEl.querySelectorAll === 'function') {
    buttons = Array.from(toggleEl.querySelectorAll('[data-mode]'));
  } else {
    buttons = Array.from(toggleEl.children || []).filter(
      (el) => el && typeof el.getAttribute === 'function' && el.getAttribute('data-mode'),
    );
  }
  const buttonFor = (mode) => buttons.find((b) => b.getAttribute('data-mode') === mode);

  let mode = typeof host.getMode === 'function' ? host.getMode() : 'raw';
  if (!MODES.includes(mode)) mode = 'raw';
  let fairCursor = null; // flattened block entry remembered as the fair cursor
  let destroyed = false;
  let switchToken = 0; // invalidates stale fade timers (and post-destroy ones)

  function syncAria() {
    for (const b of buttons) {
      const active = b.getAttribute('data-mode') === mode;
      b.setAttribute('aria-checked', active ? 'true' : 'false');
      b.setAttribute('tabindex', active ? '0' : '-1');
    }
  }

  function swapHidden(toMode) {
    const showEl = toMode === 'fair' ? fairEl : rawEl;
    const hideEl = toMode === 'fair' ? rawEl : fairEl;
    hideEl.classList.add('hidden');
    showEl.classList.remove('hidden');
  }

  function setMode(next) {
    if (!MODES.includes(next)) return;
    if (next === mode) return; // already active: a true no-op
    if (destroyed) return;

    // Compute the landing BEFORE the mode word changes: the anchors are
    // read in the outgoing view's terms.
    let land;
    if (next === 'fair') {
      const cursorBlock = blockAtLine(blockList, host.getCursorLine());
      const topBlock = blockAtLine(blockList, host.getTopLine());
      if (cursorBlock) fairCursor = cursorBlock;
      land = () => {
        if (topBlock) host.scrollToBlock(topBlock.index);
      };
    } else {
      const topEntry = blockList[host.getTopBlockIndex()];
      const cursorLine = fairCursor ? fairCursor.srcLine : topEntry ? topEntry.srcLine : null;
      land = () => {
        if (topEntry) host.scrollToLine(topEntry.srcLine);
        if (cursorLine != null) host.setCursorLine(cursorLine);
      };
    }

    // The word changes with the glasses: state flips at the START.
    mode = next;
    syncAria();
    host.applyMode(next);

    if (reducedMotion) {
      swapHidden(next);
      land();
      return;
    }

    const token = ++switchToken;
    rawEl.classList.add('mode-fade');
    fairEl.classList.add('mode-fade');
    setTimeoutFn(() => {
      if (destroyed || token !== switchToken) return;
      swapHidden(next);
      land();
    }, FADE_MID_MS);
    setTimeoutFn(() => {
      if (destroyed || token !== switchToken) return;
      rawEl.classList.remove('mode-fade');
      fairEl.classList.remove('mode-fade');
    }, FADE_MS);
  }

  function toggle() {
    setMode(mode === 'raw' ? 'fair' : 'raw');
  }

  function getMode() {
    return mode;
  }

  // The fair view calls this when the reader clicks a block: that block
  // becomes the cursor the raw view returns to.
  function notifyFairBlock(index) {
    const entry = blockList[index];
    if (entry) fairCursor = entry;
  }

  // --- listeners (every one removed by destroy()) ---
  const clickHandlers = new Map();
  for (const b of buttons) {
    const fn = () => setMode(b.getAttribute('data-mode'));
    clickHandlers.set(b, fn);
    b.addEventListener('click', fn);
  }

  function onGroupKeydown(e) {
    const key = e.key;
    let target = null;
    if (key === 'ArrowRight' || key === 'ArrowDown') {
      target = mode === 'raw' ? 'fair' : 'raw';
    } else if (key === 'ArrowLeft' || key === 'ArrowUp') {
      target = mode === 'fair' ? 'raw' : 'fair';
    } else if (key === 'Home') {
      target = buttons.length ? buttons[0].getAttribute('data-mode') : null;
    } else if (key === 'End') {
      target = buttons.length ? buttons[buttons.length - 1].getAttribute('data-mode') : null;
    }
    if (!target) return;
    if (typeof e.preventDefault === 'function') e.preventDefault();
    setMode(target);
    const btn = buttonFor(target);
    if (btn && typeof btn.focus === 'function') btn.focus();
  }
  toggleEl.addEventListener('keydown', onGroupKeydown);

  function onDocKeydown(e) {
    if ((e.ctrlKey || e.metaKey) && (e.key === 'e' || e.key === 'E')) {
      if (typeof e.preventDefault === 'function') e.preventDefault();
      toggle();
    }
  }
  doc.addEventListener('keydown', onDocKeydown);

  function destroy() {
    if (destroyed) return;
    destroyed = true;
    switchToken++; // pending fade timers become no-ops
    for (const [b, fn] of clickHandlers) b.removeEventListener('click', fn);
    clickHandlers.clear();
    toggleEl.removeEventListener('keydown', onGroupKeydown);
    doc.removeEventListener('keydown', onDocKeydown);
  }

  syncAria();
  return { toggle, setMode, getMode, notifyFairBlock, destroy };
}
