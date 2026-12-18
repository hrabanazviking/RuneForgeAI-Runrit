// frame.js — the Raw Bench editor frame: boot wiring (WS-4, JS-WIRING).
//
// CARVING SOURCE — read this plainly: when the page URL carries a file id
// (?file=<id> or /file/<id>), the bench boots HttpSource
// (./httpsource.js): the document loads from GET /file/<id>/raw and edits
// carve through POST /file/<id>/carve against the real file endpoints.
// FixtureSource (the simulated-timing seam stand-in: edit -> dirty; 400 ms quiet ->
// carving; +300 ms -> settled) is used ONLY in the demo / no-id case and
// in tests — it is not the engine, and this frame never presents it as one.
//
// The page boots in RAW mode, unconditionally. The Fair view is WS-5's
// real view, wired in ./fairview.js (parse + render + toggle + task
// boxes) and registered as window.__runritFairView.
// Stones (WS-8) and Share (WS-7) are seams: real buttons wired to
// registered handlers; with no handler they note it on the status line.
// The document name lives in this frame only (file identity is WS-2/WS-3).

import { TextModel } from './model.js';
import { BenchEditor } from './editor.js';
import { DomView } from './domview.js';
import { attachInstruments } from './instruments.js';
import { CarveWord, FixtureSource } from './carveword.js';
import { HttpSource } from './httpsource.js';
import { createFrameFairView } from './fairview.js';
import { counts as outlineCounts } from './outline.js';

const SAMPLE_TEXT = [
  '# The Lighthouse Log',
  '',
  '## Keeper: Ansel Marrow',
  '',
  'A fictional log, kept for the bench. The lamp is lit at dusk.',
  '',
  '## Night Watch',
  '',
  '- Trim the wick',
  '- Wind the clockwork',
  '- Note the *tide* and the `bell`',
  '',
  'The sea was **calm**; a [signal](https://example.invalid/signal) blinked twice.',
  '',
  '```',
  'oil: full',
  'lens: clean  # not a heading',
  '```',
  '',
  '## Morning',
  '',
  '> The gulls arrive before the light does.',
  '',
  '1. Open the shutters',
  '2. Sweep the gallery',
  '',
  '---',
  '',
  'End of entry.',
  '',
].join('\n');

// DocumentSource seam: { load(): {name, text} }. One bundled synthetic
// sample; a real source (WS-2/WS-3) replaces this object, nothing else.
export const DocumentSource = {
  load() { return { name: 'Lighthouse Log', text: SAMPLE_TEXT }; },
};

// The file id, when the bench page was opened for a real file:
// /file/<id> in the path, or ?file=<id>. No id -> the demo document.
export function fileIdFromUrl(url) {
  try {
    const u = new URL(url || (typeof location !== 'undefined' ? location.href : 'http://bench.invalid/'));
    const m = /\/file\/([^/]+)/.exec(u.pathname);
    if (m) return decodeURIComponent(m[1]);
    return u.searchParams.get('file') || null;
  } catch { return null; }
}

const $ = (id) => document.getElementById(id);
const fmtNum = (n) => Number(n).toLocaleString('en-US');
export function formatCounts(c) { return `${fmtNum(c.words)} words \u00b7 ${fmtNum(c.lines)} lines`; }
export function formatBreadcrumb(t) { return t ? `\u00a7 ${t}` : ''; }
export function formatCaretNote(t) { return `${t} \u00b7 the carving is continuous \u2014 Ctrl+S carves now, and is never needed`; }
function nowTime() { return new Date().toLocaleTimeString('en-GB', { hour12: false }); }

const panelHandlers = { stones: null, share: null, hall: null, picture: null, fair: null };
export function registerPanelHandler(name, fn) {
  if (name in panelHandlers && typeof fn === 'function') panelHandlers[name] = fn;
}

async function boot() {
  const status = (msg) => { $('status-line').textContent = msg || ''; };
  const fileId = fileIdFromUrl();
  let httpSource = null;
  let doc;
  if (fileId) {
    httpSource = new HttpSource({ fileId });
    try { doc = await httpSource.load(); }
    catch { doc = { name: fileId, text: '' }; httpSource.set('held'); status('The hall did not answer — your words are held here and will carve when it answers.'); }
  } else {
    doc = DocumentSource.load();
  }
  $('docname').value = doc.name;
  const model = new TextModel(doc.text);

  // --- Carving word over the simulated WS-2 seam -------------------------
  const carveSource = httpSource || new FixtureSource('settled', { time: nowTime() });
  new CarveWord({
    setText(t) { $('carveword').textContent = t; },
    setTone(tone) { const d = $('carvedot'); d.className = 'dot ' + tone; $('carveword').dataset.tone = tone; },
  }, carveSource);
  let quietTimer = null, settleTimer = null;
  function scheduleCarve() {
    if (httpSource) { httpSource.scheduleCarve(model.text); return; }
    carveSource.set('dirty');
    clearTimeout(quietTimer); clearTimeout(settleTimer);
    quietTimer = setTimeout(() => {
      carveSource.set('carving');
      settleTimer = setTimeout(() => carveSource.set('settled', { time: nowTime() }), 300);
    }, 400);
  }
  function carveNow() {
    if (httpSource) { httpSource.carveNow(model.text); return; }
    clearTimeout(quietTimer); clearTimeout(settleTimer);
    carveSource.set('carving');
    settleTimer = setTimeout(() => carveSource.set('settled', { time: nowTime() }), 300);
  }

  // --- Editor + view -------------------------------------------------------
  let instruments = null;
  const view = new DomView({
    root: $('view-raw'), scroll: $('rawscroll'), gutter: $('gutter'), lines: $('lines'),
    input: $('bench-input'), counts: $('counts'), breadcrumb: $('breadcrumb'), caretNote: $('caret-note'),
  }, {
    offsetToLineCol: (off) => model.offsetToLineCol(Math.max(0, Math.min(model.text.length, off))),
    lineCount: () => model.lineCount,
    formatCounts, formatBreadcrumb, formatCaretNote,
    onKey: (ev) => frameKeys(ev),
  });
  const editor = new BenchEditor({
    model, view,
    onEdit: () => { scheduleCarve(); refreshOutline(); if (instruments) instruments.find.refresh(); updateFindCount(); if (fairView) fairView.refresh(); },
    onCarveNow: () => carveNow(),
  });
  view.setEditor(editor);
  instruments = attachInstruments(editor);
  editor.setViewport({ firstLine: 0, lineCount: 40 });
  editor.focus();

  // --- Fair view (WS-5, real): created before the mode seam so the seam
  // delegates to it. toggle.js inside fairview.js binds the toggle
  // buttons' clicks and Ctrl+E itself, through its host adapter.
  let fairView = null;
  const toggleWrap = document.querySelector('.toggle');
  if ($('view-fair') && toggleWrap) {
    fairView = createFrameFairView({
      model, editor, toggleEl: toggleWrap, rawEl: $('view-raw'), fairEl: $('view-fair'), doc: document,
      applyMode(next) {
        mode = next;
        $('tools-raw').classList.toggle('hidden', next !== 'raw');
        $('tools-fair').classList.toggle('hidden', next !== 'fair');
        $('fair-notice').classList.add('hidden');
        syncToggle();
        if (next === 'raw') editor.focus();
      },
      getTopLine: () => (editor.viewport ? editor.viewport.firstLine + 1 : 1),
      scrollToLine: (n) => editor.setViewport({ firstLine: Math.max(0, n - 1), lineCount: editor.viewport ? editor.viewport.lineCount : 40 }),
      onSourceEdit: () => { scheduleCarve(); refreshOutline(); editor.render(); },
      noteCarved: () => scheduleCarve(),
      onRefusal: (reason) => status(`That task box was not changed (${reason}) — the source is untouched.`),
    });
    window.__runritFairView = fairView;
  }

  // --- Mode seam (boots RAW; fair delegates or honestly refuses) ---------
  let mode = 'raw';
  function setMode(next) {
    if (fairView) { fairView.setMode(next); return fairView.getMode() === next; }
    const stage = $('stage');
    stage.classList.add('mode-fade');
    setTimeout(() => stage.classList.remove('mode-fade'), 150);
    if (next === 'fair') {
      const fair = window.__runritFairView;
      if (fair && (typeof fair.activate === 'function' || typeof fair === 'function')) {
        mode = 'fair';
        if (typeof fair === 'function') fair(editor); else fair.activate(editor);
        syncToggle(); return true;
      }
      $('fair-notice').classList.remove('hidden');
      mode = 'raw'; syncToggle();
      status('Fair view arrives with WS-5 — the bench stays in Raw and the source is untouched.');
      return false;
    }
    mode = 'raw'; $('fair-notice').classList.add('hidden'); syncToggle(); return true;
  }
  function syncToggle() {
    $('btn-raw').setAttribute('aria-checked', mode === 'raw' ? 'true' : 'false');
    $('btn-fair').setAttribute('aria-checked', mode === 'fair' ? 'true' : 'false');
    $('btn-raw').tabIndex = mode === 'raw' ? 0 : -1;
    $('btn-fair').tabIndex = mode === 'fair' ? 0 : -1;
  }
  if (!fairView) {
    $('btn-raw').addEventListener('click', () => setMode('raw'));
    $('btn-fair').addEventListener('click', () => setMode('fair'));
  }
  for (const btn of fairView ? [] : [$('btn-raw'), $('btn-fair')]) {
    btn.addEventListener('keydown', (ev) => {
      if (ev.key === 'ArrowRight' || ev.key === 'ArrowLeft') {
        ev.preventDefault();
        const toFair = btn.id === 'btn-raw';
        setMode(toFair ? 'fair' : 'raw');
        (mode === 'fair' ? $('btn-fair') : $('btn-raw')).focus();
      }
    });
  }

  // --- Find bar ------------------------------------------------------------
  function findOpts() { return { regex: $('find-regex').checked, caseSensitive: $('find-case').checked, wholeWord: $('find-word').checked }; }
  function updateFindCount() {
    if (!instruments) return;
    $('find-count').textContent = instruments.find.countWord();
    $('find-error').textContent = instruments.find.error || '';
  }
  function runFind() { instruments.find.setQuery($('find-query').value, findOpts()); updateFindCount(); }
  function openFind(replace) {
    $('findbar').classList.remove('hidden');
    if (replace) $('replace-query').focus(); else $('find-query').focus();
    if ($('find-query').value) runFind();
  }
  $('find-query').addEventListener('input', runFind);
  for (const id of ['find-regex', 'find-case', 'find-word']) $(id).addEventListener('change', runFind);
  document.querySelectorAll('[data-find]').forEach((b) => b.addEventListener('click', () => {
    const a = b.getAttribute('data-find');
    if (a === 'next') instruments.find.next();
    else if (a === 'prev') instruments.find.prev();
    else if (a === 'replace') instruments.find.replaceCurrent($('replace-query').value);
    else if (a === 'replace-all') instruments.find.replaceAllInDocument($('replace-query').value);
    else if (a === 'close') { $('findbar').classList.add('hidden'); editor.focus(); }
    updateFindCount();
  }));

  // --- Go to line ------------------------------------------------------------
  function openGoTo() { $('gotobar').classList.remove('hidden'); $('goto-input').focus(); $('goto-input').select(); }
  function doGoTo() {
    const r = instruments.goTo.goTo($('goto-input').value);
    $('goto-error').textContent = r.ok ? '' : (r.error || 'Not a line number');
    if (r.ok) { $('gotobar').classList.add('hidden'); editor.focus(); }
  }
  $('goto-go').addEventListener('click', doGoTo);
  $('goto-input').addEventListener('keydown', (ev) => { if (ev.key === 'Enter') doGoTo(); if (ev.key === 'Escape') { $('gotobar').classList.add('hidden'); editor.focus(); } });

  // --- Outline -----------------------------------------------------------------
  function refreshOutline() {
    if (!instruments || $('outline-panel').classList.contains('hidden')) return;
    const list = $('outline-list'); list.innerHTML = '';
    const walk = (nodes, depth) => {
      for (const node of nodes) {
        const li = document.createElement('li');
        const btn = document.createElement('button');
        btn.textContent = node.heading.text; btn.style.paddingLeft = `${4 + depth * 14}px`;
        btn.addEventListener('click', () => { instruments.outline.walkTo(node.heading); editor.focus(); });
        li.appendChild(btn); list.appendChild(li); walk(node.children || [], depth + 1);
      }
    };
    walk(instruments.outline.tree(), 0);
  }
  function toggleOutline() { $('outline-panel').classList.toggle('hidden'); refreshOutline(); }

  // --- Frame-level chords -------------------------------------------------------
  function frameKeys(ev) {
    const ctrl = !!(ev.ctrlKey || ev.metaKey);
    if (!ctrl) {
      if (ev.key === 'F2') { $('docname').focus(); $('docname').select(); return true; }
      return false;
    }
    const k = (ev.key || '').toLowerCase();
    if (k === 'e') { if (fairView) return false; setMode(mode === 'raw' ? 'fair' : 'raw'); return true; }
    if (k === 'f') { openFind(false); return true; }
    if (k === 'h') { openFind(true); return true; }
    if (k === 'g') { openGoTo(); return true; }
    if (k === 'o' && ev.shiftKey) { toggleOutline(); return true; }
    return false;
  }
  document.addEventListener('keydown', (ev) => { if (frameKeys(ev)) ev.preventDefault(); });

  // --- Menus + toolbar actions ----------------------------------------------------
  function primaryRange() {
    const sel = editor.selections[editor.selections.length - 1];
    return { lo: Math.min(sel.anchor, sel.focus), hi: Math.max(sel.anchor, sel.focus) };
  }
  function selectedText() { const r = primaryRange(); return model.text.slice(r.lo, r.hi); }
  function setCaret(off) {
    editor.selections = [{ anchor: off, focus: off }];
    if (typeof editor._afterCaretMove === 'function') editor._afterCaretMove(); else editor.render();
  }
  function surround(before, after) {
    const r = primaryRange(); const text = model.text.slice(r.lo, r.hi);
    editor.insertText(before + text + after);
    if (r.lo === r.hi) setCaret(r.lo + before.length);
  }
  function lineTransform(fn) {
    const { line } = model.offsetToLineCol(editor.caretOffset);
    const start = model.lineStart(line), end = model.lineEnd(line);
    editor.selections = [{ anchor: start, focus: end }];
    editor.insertText(fn(model.lineText(line)));
  }
  const stripHeading = (t) => t.replace(/^\s*#{1,6}\s+/, '');
  // Clipboard through the editor seam: navigator.clipboard first, a
  // temporary textarea + execCommand only as fallback (never relied on).
  async function writeClipboard(text) {
    try { if (navigator.clipboard && navigator.clipboard.writeText) { await navigator.clipboard.writeText(text); return true; } } catch { /* fall through */ }
    try {
      const ta = document.createElement('textarea');
      ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      const ok = typeof document.execCommand === 'function' && document.execCommand('copy');
      ta.remove(); editor.focus(); return !!ok;
    } catch { return false; }
  }
  async function doCopy(cut) {
    const text = selectedText();
    if (!text) { status(cut ? 'Nothing is selected to cut.' : 'Nothing is selected to copy.'); return; }
    if (await writeClipboard(text)) { if (cut) editor.insertText(''); status(cut ? 'Cut to the clipboard.' : 'Copied to the clipboard.'); }
    else status('The browser withheld clipboard writing \u2014 the text was left untouched.');
  }
  async function doPaste() {
    try {
      if (!navigator.clipboard || typeof navigator.clipboard.readText !== 'function') throw new Error('no readText');
      const text = await navigator.clipboard.readText();
      if (text) { editor.insertText(text); status('Pasted from the clipboard.'); } else status('The clipboard is empty.');
    } catch { status('Paste was withheld by the browser \u2014 the browser did not grant clipboard reading.'); }
  }
  function takeCopyMd() {
    const name = ($('docname').value || 'document').trim() || 'document';
    const file = name.toLowerCase().endsWith('.md') ? name : `${name}.md`;
    const url = URL.createObjectURL(new Blob([model.text], { type: 'text/markdown' }));
    const a = document.createElement('a'); a.href = url; a.download = file;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    status(`Took a copy (.md) of \u201c${file}\u201d.`);
  }
  function wordCount() {
    const c = outlineCounts(model.text);
    $('wordcount-body').textContent = `${fmtNum(c.words)} words \u00b7 ${fmtNum(c.lines)} lines \u00b7 ${fmtNum(c.proseWords)} prose-only words`;
    $('wordcount-dialog').showModal();
  }
  function openStones() {
    if (panelHandlers.stones) panelHandlers.stones(editor);
    else status('Stones arrive with WS-8 \u2014 no Stones panel is registered with this frame yet.');
  }
  function seam(handlerName, label, owner) {
    const fn = panelHandlers[handlerName];
    if (fn) fn(editor, label);
    else status(`${label} arrives with ${owner} \u2014 no panel for it is registered with this frame yet.`);
  }
  const hallSeam = (label) => seam('hall', label, 'WS-3, the Hall');
  const fairSeam = (label) => seam('fair', label, 'WS-5');
  const actions = {
    'carve-now': () => carveNow(),
    'new': () => hallSeam('New'),
    'open': () => hallSeam('Open\u2026'),
    'take-copy-md': () => takeCopyMd(),
    'take-copy-html': () => fairSeam('Take a copy (.html)'),
    'make-copy': () => hallSeam('Make a copy'),
    'rename': () => { $('docname').focus(); $('docname').select(); },
    'move-shelf': () => hallSeam('Move to shelf'),
    'move-trash': () => hallSeam('Move to Trash'),
    'stones': () => openStones(),
    'back': () => status('Back to the Hall is the shell seam (WS-1) \u2014 this frame is the bench page itself.'),
    'undo': () => editor.handleKey({ key: 'z', ctrlKey: true }),
    'redo': () => editor.handleKey({ key: 'Z', ctrlKey: true, shiftKey: true }),
    'redo-alt': () => editor.handleKey({ key: 'y', ctrlKey: true }),
    'cut': () => doCopy(true),
    'copy': () => doCopy(false),
    'paste': () => doPaste(),
    'select-all': () => editor.handleKey({ key: 'a', ctrlKey: true }),
    'find': () => openFind(false), 'replace': () => openFind(true), 'goto': () => openGoTo(),
    'add-next': () => instruments.addNextOccurrence(),
    'toggle-comment': () => instruments.toggleComment(),
    'toggle-autoclose': () => status(`Auto-close ${instruments.toggleAutoClose() ? 'on' : 'off'}`),
    'mode-raw': () => setMode('raw'), 'mode-fair': () => setMode('fair'),
    'outline': () => toggleOutline(),
    'wrap': () => { instruments.wrap = !instruments.wrap; view.setWrap(instruments.wrap); $('status-wrap').textContent = `wrap: ${instruments.wrap ? 'on' : 'off'}`; },
    'line-numbers': () => $('view-raw').classList.toggle('no-lines'),
    'dark-page': () => { const on = $('stage').classList.toggle('dark-page'); status(`Dark page ${on ? 'on' : 'off'} \u2014 the page ground around the bench is ${on ? 'darkened' : 'the design ground'}.`); },
    'insert-link': () => { const t = selectedText(); editor.insertText(`[${t || 'text'}](url)`); },
    'picture-store': () => seam('picture', 'Picture from the Store', 'WS-6'),
    'insert-table': () => editor.insertText('\n\n| Column 1 | Column 2 |\n| --- | --- |\n|  |  |\n'),
    'insert-heading': () => editor.insertText('## '),
    'insert-list': () => editor.insertText('- '),
    'insert-code': () => { const t = selectedText(); if (t) surround('```\n', '\n```'); else { const r = primaryRange(); editor.insertText('```\n\n```'); setCaret(r.lo + 4); } },
    'rune-stone': () => editor.insertText('\n\n---\n\n'),
    'format-heading-1': () => lineTransform((t) => `# ${stripHeading(t)}`),
    'format-heading-2': () => lineTransform((t) => `## ${stripHeading(t)}`),
    'format-heading-3': () => lineTransform((t) => `### ${stripHeading(t)}`),
    'format-bold': () => surround('**', '**'),
    'format-italic': () => surround('*', '*'),
    'format-code': () => surround('`', '`'),
    'format-quote': () => lineTransform((t) => `> ${t}`),
    'format-list': () => lineTransform((t) => `- ${t}`),
    'spellcheck-fair': () => fairSeam('Spell-check the fair view'),
    'word-count': () => wordCount(),
    'keyboard-map': () => $('keyboard-dialog').showModal(),
    'about': () => $('about-dialog').showModal(),
  };
  document.querySelectorAll('[data-action]').forEach((el) => el.addEventListener('click', () => {
    const fn = actions[el.getAttribute('data-action')]; if (fn) fn(); closeMenus();
  }));
  document.querySelectorAll('[data-close-dialog]').forEach((b) => b.addEventListener('click', () => $(b.getAttribute('data-close-dialog')).close()));
  function closeMenus() { document.querySelectorAll('.dropdown').forEach((d) => d.classList.add('hidden')); }
  document.querySelectorAll('.menu-btn').forEach((btn) => btn.addEventListener('click', () => {
    const dd = document.querySelector(`[data-dropdown="${btn.getAttribute('data-menu')}"]`);
    const wasHidden = dd.classList.contains('hidden'); closeMenus(); if (wasHidden) dd.classList.remove('hidden');
  }));
  document.addEventListener('click', (ev) => { if (!ev.target.closest('.menu')) closeMenus(); });

  // --- Docbar seams: Stones / Share / rename --------------------------------------
  $('btn-stones').addEventListener('click', () => openStones());
  $('btn-share').addEventListener('click', () => {
    if (panelHandlers.share) panelHandlers.share(editor);
    else status('Share arrives with WS-7 — no Share panel is registered with this frame yet.');
  });
  $('btn-back').addEventListener('click', () => actions['back']());
  let committedName = doc.name;
  $('docname').addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter') { committedName = $('docname').value; $('docname').blur(); editor.focus(); status(`Renamed to “${committedName}” (the name lives in this frame only).`); }
    if (ev.key === 'Escape') { $('docname').value = committedName; $('docname').blur(); editor.focus(); }
  });

  window.__runritFrame = { editor, view, instruments, setMode, registerPanelHandler, openStones, actions, fairView, httpSource, fileId, get mode() { return mode; } };
  syncToggle();
  status('');
  return window.__runritFrame;
}

if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
}
