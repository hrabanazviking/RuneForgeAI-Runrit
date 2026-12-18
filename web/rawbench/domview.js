// domview.js — DomView: the real-DOM view adapter for the Raw Bench (WS-4 frame).
// Implements the adapter interface finalised in editor.js's header:
//   renderWindow(payload) / setCounts(raw) / setBreadcrumb(text) /
//   setCaretNote(text) / focusInput()
// No document access at import time: the constructor receives element refs.
//
// SELECTION-MAPPING SEAM (finalised here): renderWindow payload selections
// are OFFSET pairs {anchor, focus} into model.text. DomView does NOT own a
// model. The frame supplies options.offsetToLineCol(offset) -> {line, col}
// (backed by TextModel.offsetToLineCol) at construction. DomView maps each
// selection through that callback, intersects it with the rendered window,
// and paints selection/caret overlays in monospace metrics (measured char
// width + line height). That is the whole seam: offsets in, line/col out,
// the model never leaks into the view.
//
// Soft wrap is a CSS-class toggle only (setWrap): no layout logic here.

export function escapeHtml(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function safeClass(cls) {
  return typeof cls === 'string' && /^[A-Za-z0-9_-]+$/.test(cls) ? cls : null;
}

// PURE: payload -> [{n, html}]. Walks each line's spans over the RAW text:
// span offsets index the raw line text (never the escaped output); every
// text segment is HTML-escaped BEFORE any <span> wrapping. Document text
// is data, never markup.
export function rowsFor(payload) {
  const lines = (payload && payload.lines) || [];
  return lines.map((line) => {
    const text = line.text ?? '';
    const spans = Array.isArray(line.spans) ? line.spans : [];
    let html = '';
    let cursor = 0;
    const ordered = [...spans].sort((a, b) => a.start - b.start);
    for (const span of ordered) {
      const start = Math.max(cursor, Math.min(text.length, span.start));
      const end = Math.max(start, Math.min(text.length, span.end));
      if (start > cursor) html += escapeHtml(text.slice(cursor, start));
      if (end > start) {
        const seg = escapeHtml(text.slice(start, end));
        const cls = safeClass(span.cls);
        html += cls ? `<span class="${cls}">${seg}</span>` : seg;
        cursor = end;
      }
    }
    if (cursor < text.length) html += escapeHtml(text.slice(cursor));
    return { n: line.n, html };
  });
}

export class DomView {
  // refs: { root, scroll, gutter, lines, input, counts, breadcrumb, caretNote }
  // options: { offsetToLineCol, lineCount, formatCounts, formatBreadcrumb,
  //            formatCaretNote, onKey }
  constructor(refs, options = {}) {
    if (!refs || !refs.lines || !refs.input) throw new TypeError('DomView: refs.lines and refs.input are required');
    this.refs = refs;
    this.options = options;
    this.editor = options.editor || null;
    this.payload = null;
    this.charWidth = 8;
    this.lineHeight = 22;
    this.wrap = false;
    this._wire();
  }
  setEditor(editor) { this.editor = editor; }
  _measure() {
    const doc = this.refs.lines.ownerDocument;
    if (!doc) return;
    const probe = doc.createElement('span');
    probe.textContent = 'xxxxxxxxxx';
    probe.style.cssText = 'position:absolute;visibility:hidden;white-space:pre';
    this.refs.lines.appendChild(probe);
    const w = probe.getBoundingClientRect().width / 10;
    if (w > 0) this.charWidth = w;
    const lh = probe.getBoundingClientRect().height;
    if (lh > 0) this.lineHeight = lh;
    probe.remove();
  }
  _wire() {
    const { scroll, lines, input } = this.refs;
    if (scroll) scroll.addEventListener('scroll', () => {
      if (!this.editor || !this.payload) return;
      const firstLine = Math.max(0, Math.floor(scroll.scrollTop / this.lineHeight));
      const lineCount = Math.max(1, Math.ceil(scroll.clientHeight / this.lineHeight));
      if (firstLine !== this._lastFirst || lineCount !== this._lastCount) {
        this._lastFirst = firstLine; this._lastCount = lineCount;
        this.editor.setViewport({ firstLine, lineCount });
      }
    });
    if (lines) lines.addEventListener('mousedown', (ev) => {
      if (!this.editor) return;
      const row = ev.target && ev.target.closest ? ev.target.closest('[data-line]') : null;
      const line = row ? Number(row.getAttribute('data-line')) : (this.payload ? this.payload.firstLine : 0);
      const rect = lines.getBoundingClientRect();
      const col = Math.max(0, Math.floor((ev.clientX - rect.left + (scroll ? scroll.scrollLeft : 0) - 14) / this.charWidth));
      this.editor.handleClick({ line, col, altKey: !!ev.altKey });
      this.focusInput();
    });
    input.addEventListener('keydown', (ev) => {
      if (this.options.onKey && this.options.onKey(ev) === true) { ev.preventDefault(); return; }
      if (!this.editor) return;
      const res = this.editor.handleKey({ key: ev.key, ctrlKey: ev.ctrlKey, metaKey: ev.metaKey, altKey: ev.altKey, shiftKey: ev.shiftKey });
      if (res && res.preventDefault) ev.preventDefault();
    });
    input.addEventListener('beforeinput', (ev) => {
      if (!this.editor) return;
      // Paste / drop / composition only: printable keys are handled on keydown.
      if (ev.inputType === 'insertFromPaste' || ev.inputType === 'insertFromDrop' || ev.inputType === 'insertCompositionText') {
        let text = ev.data;
        if (!text && ev.dataTransfer) text = ev.dataTransfer.getData('text/plain');
        if (text) { this.editor.insertText(text); ev.preventDefault(); }
      }
    });
  }
  setWrap(on) {
    this.wrap = !!on;
    const el = this.refs.root || this.refs.scroll;
    if (el && el.classList) el.classList.toggle('wrap-on', this.wrap);
  }
  renderWindow(payload) {
    this.payload = payload;
    if (!this._measured) { this._measure(); this._measured = true; }
    const rows = rowsFor(payload);
    const doc = this.refs.lines.ownerDocument;
    if (this.refs.gutter) {
      this.refs.gutter.innerHTML = rows.map((r) =>
        `<div class="ln${r.n === payload.cursorLine ? ' cur' : ''}" data-line="${r.n}">${r.n + 1}</div>`).join('');
    }
    this.refs.lines.innerHTML = rows.map((r) =>
      `<div class="row${r.n === payload.cursorLine ? ' cur' : ''}" data-line="${r.n}">${r.html || ' '}</div>`).join('');
    if (this.refs.lines.style && typeof this.options.lineCount === 'function') {
      this.refs.lines.style.paddingTop = '0px';
    }
    this._paintSelections(payload, doc);
  }
  _paintSelections(payload, doc) {
    if (!doc || typeof this.options.offsetToLineCol !== 'function') return;
    const overlay = doc.createElement('div');
    overlay.className = 'selections';
    const first = payload.firstLine;
    const last = first + payload.lines.length - 1;
    for (const sel of payload.selections || []) {
      const a = this.options.offsetToLineCol(sel.anchor);
      const f = this.options.offsetToLineCol(sel.focus);
      const lo = Math.min(sel.anchor, sel.focus), hi = Math.max(sel.anchor, sel.focus);
      const loLC = lo === sel.anchor ? a : f, hiLC = lo === sel.anchor ? f : a;
      if (lo === hi) {
        if (f.line >= first && f.line <= last) {
          const caret = doc.createElement('div');
          caret.className = 'caret';
          caret.style.left = `${f.col * this.charWidth}px`;
          caret.style.top = `${(f.line - first) * this.lineHeight}px`;
          caret.style.height = `${this.lineHeight}px`;
          overlay.appendChild(caret);
        }
        continue;
      }
      for (let line = loLC.line; line <= hiLC.line; line++) {
        if (line < first || line > last) continue;
        const from = line === loLC.line ? loLC.col : 0;
        const to = line === hiLC.line ? hiLC.col : 100000;
        const seg = doc.createElement('div');
        seg.className = 'sel';
        seg.style.left = `${from * this.charWidth}px`;
        seg.style.width = `${Math.max(this.charWidth, (Math.min(to, from + 1000) - from) * this.charWidth)}px`;
        seg.style.top = `${(line - first) * this.lineHeight}px`;
        seg.style.height = `${this.lineHeight}px`;
        overlay.appendChild(seg);
      }
    }
    this.refs.lines.appendChild(overlay);
  }
  setCounts(counts) {
    if (!this.refs.counts) return;
    const fmt = this.options.formatCounts || ((c) => `${c.words} words \u00b7 ${c.lines} lines`);
    this.refs.counts.textContent = fmt(counts);
  }
  setBreadcrumb(text) {
    if (!this.refs.breadcrumb) return;
    const fmt = this.options.formatBreadcrumb || ((t) => t);
    this.refs.breadcrumb.textContent = fmt(text || '');
  }
  setCaretNote(text) {
    if (!this.refs.caretNote) return;
    const fmt = this.options.formatCaretNote || ((t) => t);
    this.refs.caretNote.textContent = fmt(text || '');
  }
  focusInput() { if (this.refs.input && this.refs.input.focus) this.refs.input.focus(); }
}
