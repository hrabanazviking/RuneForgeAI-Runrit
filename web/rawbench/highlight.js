// highlight.js — Markdown paint for the Raw Bench (WS-4).
// Paint only: consumes line text, returns span ranges + classes.
// Never returns altered text. Concatenating a line's span texts
// (line.slice(start, end) for each span) reproduces the line exactly,
// and spans tile the whole line: no gaps, no overlaps.
// Classes: md-h, md-mark, md-code, md-fence, md-em, md-url, md-li,
// plus md-text for unclassed prose (so the tiling property is total).

export function initialState() {
  return { inFence: false, fenceChar: null, fenceLen: 0, inFrontMatter: false, firstLine: true, prevWasProse: false };
}

function normState(s) {
  const d = initialState();
  if (!s) return d;
  return {
    inFence: !!s.inFence,
    fenceChar: s.fenceChar ?? null,
    fenceLen: s.fenceLen ?? 0,
    inFrontMatter: !!s.inFrontMatter,
    firstLine: s.firstLine === undefined ? true : !!s.firstLine,
    prevWasProse: !!s.prevWasProse,
  };
}

// Span builder: collects (start,end,cls), merges neighbours, fills gaps.
class Builder {
  constructor(line, baseCls) { this.line = line; this.base = baseCls; this.spans = []; }
  push(start, end, cls) {
    if (end <= start) return;
    const last = this.spans[this.spans.length - 1];
    if (last && last.end === start && last.cls === cls) { last.end = end; return; }
    if (last && last.end > start) start = last.end; // defensive: never overlap
    if (end <= start) return;
    this.spans.push({ start, end, cls });
  }
  fill(from, to, cls) { this.push(from, to, cls ?? this.base); }
  finish() {
    const out = [];
    let cur = 0;
    for (const s of this.spans) {
      if (s.start > cur) out.push({ start: cur, end: s.start, cls: this.base });
      out.push(s); cur = s.end;
    }
    if (cur < this.line.length) out.push({ start: cur, end: this.line.length, cls: this.base });
    // merge adjacent same-class spans created by gap filling
    const merged = [];
    for (const s of out) {
      const l = merged[merged.length - 1];
      if (l && l.end === s.start && l.cls === s.cls) l.end = s.end; else merged.push({ ...s });
    }
    return this.line.length === 0 ? [] : merged;
  }
}

const FENCE_OPEN = /^(\s{0,3})(`{3,}|~{3,})(.*)$/;
function fenceClose(line, ch, len) {
  const m = line.match(/^\s{0,3}(`{3,}|~{3,})\s*$/);
  return !!(m && m[1][0] === ch && m[1].length >= len);
}

// Inline scanner: paints code, emphasis, links/images, bare URLs, table pipes
// within line[from..to). Plain runs get baseCls.
function scanInline(b, line, from, to, baseCls) {
  let i = from;
  const plain = (a, z) => b.fill(a, z, baseCls);
  while (i < to) {
    const c = line[i];
    if (c === '\\' && i + 1 < to) { plain(i, i + 2); i += 2; continue; }
    if (c === '|') { b.push(i, i + 1, 'md-mark'); i++; continue; }
    if (c === '`') {
      let run = 1; while (i + run < to && line[i + run] === '`') run++;
      const ticks = '`'.repeat(run);
      const close = line.indexOf(ticks, i + run);
      // require the closing run to be exactly `run` long (not part of a longer run)
      if (close !== -1 && close + run <= to && line[close + run] !== '`' && line[close - 1] !== '`') {
        b.push(i, close + run, 'md-code'); i = close + run; continue;
      }
      plain(i, i + run); i += run; continue;
    }
    if (c === '!' && line[i + 1] === '[') {
      const r = scanLink(b, line, i, to, true);
      if (r) { i = r; continue; }
      plain(i, i + 1); i++; continue;
    }
    if (c === '[') {
      const r = scanLink(b, line, i, to, false);
      if (r) { i = r; continue; }
      plain(i, i + 1); i++; continue;
    }
    if (c === '<') {
      const m = line.slice(i, to).match(/^<((?:https?|mailto):[^\s>]+)>/);
      if (m) { b.push(i, i + m[0].length, 'md-url'); i += m[0].length; continue; }
      plain(i, i + 1); i++; continue;
    }
    if (c === 'h' && (line.startsWith('http://', i) || line.startsWith('https://', i))) {
      const m = line.slice(i, to).match(/^https?:\/\/[^\s)\]]+/);
      if (m) { b.push(i, i + m[0].length, 'md-url'); i += m[0].length; continue; }
    }
    if (c === '*' || c === '_' || c === '~') {
      const r = scanEmphasis(b, line, i, to);
      if (r) { i = r; continue; }
      plain(i, i + 1); i++; continue;
    }
    plain(i, i + 1); i++;
  }
}

function scanLink(b, line, i, to, isImage) {
  const open = isImage ? i + 1 : i; // index of '['
  const closeBracket = findCloseBracket(line, open, to);
  if (closeBracket === -1) return 0;
  const after = closeBracket + 1;
  if (line[after] === '(') {
    const closeParen = findCloseParen(line, after, to);
    if (closeParen === -1) return 0;
    b.push(i, after, 'md-em');            // ![text] / [text]
    b.push(after, closeParen + 1, 'md-url'); // (url "title")
    return closeParen + 1;
  }
  if (line[after] === '[') { // reference link: [text][ref]
    const close2 = line.indexOf(']', after + 1);
    if (close2 !== -1 && close2 < to) {
      b.push(i, after, 'md-em');
      b.push(after, close2 + 1, 'md-url');
      return close2 + 1;
    }
  }
  // bare [text] with no destination: not a link; leave as prose
  return 0;
}

function findCloseBracket(line, open, to) {
  let depth = 0;
  for (let j = open; j < to; j++) {
    if (line[j] === '\\') { j++; continue; }
    if (line[j] === '[') depth++;
    if (line[j] === ']') { depth--; if (depth === 0) return j; }
  }
  return -1;
}
function findCloseParen(line, open, to) {
  let depth = 0;
  for (let j = open; j < to; j++) {
    if (line[j] === '\\') { j++; continue; }
    if (line[j] === '(') depth++;
    if (line[j] === ')') { depth--; if (depth === 0) return j; }
  }
  return -1;
}

function scanEmphasis(b, line, i, to) {
  const c = line[i];
  // intraword underscore is not emphasis
  if (c === '_' && i > 0 && /[A-Za-z0-9]/.test(line[i - 1])) return 0;
  let run = 1; while (i + run < to && line[i + run] === c) run++;
  const tryLens = c === '~' ? [2] : (run >= 2 ? [2, 1] : [1]);
  for (const len of tryLens) {
    if (c === '~' && len !== 2) continue;
    const marker = c.repeat(len);
    let search = i + len;
    while (search < to) {
      const close = line.indexOf(marker, search);
      if (close === -1 || close + len > to) break;
      const content = line.slice(i + len, close);
      const afterOk = c !== '_' || close + len >= to || !/[A-Za-z0-9]/.test(line[close + len]);
      if (content.length > 0 && !/^\s/.test(content) && !/\s$/.test(content) && afterOk) {
        b.push(i, close + len, 'md-em');
        return close + len;
      }
      search = close + 1;
    }
  }
  return 0;
}

export function highlightLine(line, state) {
  const st = normState(state);
  const next = { ...st, firstLine: false };
  const done = (spans, extra) => ({ spans, state: { ...next, ...(extra || {}) } });
  if (typeof line !== 'string') line = String(line ?? '');

  // --- inside front matter: content dimmed, closing --- / ... is the fence
  if (st.inFrontMatter) {
    const t = line.trim();
    if (t === '---' || t === '...') {
      return done([{ start: 0, end: line.length, cls: 'md-fence' }].filter(s => s.end > s.start), { inFrontMatter: false, prevWasProse: false });
    }
    return done(line.length ? [{ start: 0, end: line.length, cls: 'md-mark' }] : [], { prevWasProse: false });
  }

  // --- front matter opens only on the very first line, exactly ---
  if (st.firstLine && line.trim() === '---') {
    return done(line.length ? [{ start: 0, end: line.length, cls: 'md-fence' }] : [], { inFrontMatter: true, prevWasProse: false });
  }

  // --- inside a fence: NOTHING else is recognised
  if (st.inFence) {
    if (fenceClose(line, st.fenceChar, st.fenceLen)) {
      return done(line.length ? [{ start: 0, end: line.length, cls: 'md-fence' }] : [], { inFence: false, fenceChar: null, fenceLen: 0, prevWasProse: false });
    }
    return done(line.length ? [{ start: 0, end: line.length, cls: 'md-code' }] : [], { prevWasProse: false });
  }

  // --- fence opens
  const fm = line.match(FENCE_OPEN);
  if (fm && !(fm[2][0] === '`' && fm[3].includes('`'))) {
    return done(line.length ? [{ start: 0, end: line.length, cls: 'md-fence' }] : [], { inFence: true, fenceChar: fm[2][0], fenceLen: fm[2].length, prevWasProse: false });
  }

  const b = new Builder(line, 'md-text');

  // --- setext underline / thematic break: a whole-line marker.
  // === / --- under a prose line is a setext underline; standing alone,
  // --- / *** / ___ is a thematic break. Paint is identical: md-mark.
  const trimmed = line.trim();
  if (/^=+$/.test(trimmed) || /^-+$/.test(trimmed) || /^([*_])(\s*\1){2,}\s*$/.test(trimmed)) {
    const lead = line.indexOf(trimmed[0]);
    b.fill(0, lead); b.push(lead, lead + trimmed.length, 'md-mark'); b.fill(lead + trimmed.length, line.length);
    return done(b.finish(), { prevWasProse: false });
  }

  let pos = 0;
  let baseCls = 'md-text';
  let isProse = trimmed.length > 0;

  // --- ATX heading
  const hm = line.match(/^(\s{0,3})(#{1,6})(\s+|$)/);
  if (hm) {
    b.fill(0, hm[1].length);
    b.push(hm[1].length, hm[1].length + hm[2].length, 'md-mark');
    pos = hm[1].length + hm[2].length;
    baseCls = 'md-h'; isProse = false;
    // closing hash run painted as marker; scan the middle inline
    const rest = line.slice(pos);
    const cm = rest.match(/\s+(#+)\s*$/);
    let contentEnd = line.length;
    let hashStart = -1;
    if (cm) { hashStart = line.length - (rest.length - (cm.index + cm[0].indexOf(cm[1]))); contentEnd = hashStart; }
    scanInline(b, line, pos, contentEnd, baseCls);
    if (cm) { b.push(hashStart, hashStart + cm[1].length, 'md-mark'); b.fill(hashStart + cm[1].length, line.length, baseCls); }
    return done(b.finish(), { prevWasProse: false });
  }

  // --- blockquote (possibly nested)
  const qm = line.match(/^(\s{0,3}(?:>\s?)+)/);
  if (qm) { b.push(0, qm[1].length, 'md-mark'); pos = qm[1].length; isProse = false; }

  // --- list marker (+ optional task box)
  const lm = line.slice(pos).match(/^(\s*)([-*+]|\d{1,9}[.)])(\s+)/);
  if (lm) {
    const mStart = pos + lm[1].length;
    b.fill(pos, mStart);
    b.push(mStart, mStart + lm[2].length, 'md-li');
    pos = mStart + lm[2].length;
    b.fill(pos, pos + lm[3].length);
    pos += lm[3].length;
    const tm = line.slice(pos).match(/^\[[ xX]\](\s+)/);
    if (tm) { const boxLen = tm[0].length - tm[1].length; b.push(pos, pos + boxLen, 'md-mark'); pos += boxLen; }
    isProse = false;
  }

  scanInline(b, line, pos, line.length, baseCls);
  return done(b.finish(), { prevWasProse: isProse });
}

export function highlightDocument(text) {
  const lines = String(text ?? '').split('\n');
  let state = initialState();
  return lines.map((line) => {
    const r = highlightLine(line, state);
    state = r.state;
    return r.spans;
  });
}
