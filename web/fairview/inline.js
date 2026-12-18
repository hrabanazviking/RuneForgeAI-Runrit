// inline.js — Runrit fair view: inline Markdown rendering.
// Vanilla ES module, zero dependencies. DESIGN.md §6.6: links open in a
// new tab with their destination shown on hover (a door tells where it
// leads); pictures render from the Store via ctx.renderImage when given.

const ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' };

// One escaping function for both text and attribute contexts.
export function escapeHtml(s) {
  return String(s).replace(/[&<>"]/g, (c) => ESCAPES[c]);
}

const ALLOWED_HREF_PREFIXES = ['http://', 'https://', 'mailto:', '#', '/', './', '../', 'store:'];
const PUNCT = /[!-/:-@\[-`{-~]/;

function probeHref(href) {
  // Strip whitespace/control characters before the policy check so that
  // tricks like "java\tscript:" or a padded scheme cannot slip past.
  return String(href).replace(/[\u0000-\u0020]+/g, '').toLowerCase();
}

function hrefAllowed(href) {
  const probe = probeHref(href);
  return ALLOWED_HREF_PREFIXES.some((p) => probe.startsWith(p));
}

function isHttp(href) {
  const probe = probeHref(href);
  return probe.startsWith('http://') || probe.startsWith('https://');
}

function anchorHtml(href, title, innerHtml) {
  const shown = title == null ? href : title;
  let out = `<a href="${escapeHtml(href)}" title="${escapeHtml(shown)}"`;
  if (isHttp(href)) out += ' target="_blank" rel="noopener noreferrer"';
  return out + `>${innerHtml}</a>`;
}

function runLen(s, i, ch) {
  let n = 0;
  while (s[i + n] === ch) n++;
  return n;
}

// Find a closing run of exactly n backticks at or after `from`.
function findCodeClose(s, from, n) {
  let j = from;
  while (j < s.length) {
    if (s[j] === '`') {
      const r = runLen(s, j, '`');
      if (r === n) return j;
      j += r;
    } else j++;
  }
  return -1;
}

// Index of the ']' matching the '[' at openIdx, or -1. Skips escapes
// and code spans; nested brackets balance.
function findClosingBracket(s, openIdx) {
  let depth = 0;
  for (let i = openIdx; i < s.length; i++) {
    const c = s[i];
    if (c === '\\') { i++; continue; }
    if (c === '`') {
      const run = runLen(s, i, '`');
      const close = findCodeClose(s, i + run, run);
      i = (close === -1 ? i + run : close + run) - 1;
      continue;
    }
    if (c === '[') depth++;
    else if (c === ']') { depth--; if (depth === 0) return i; }
  }
  return -1;
}

// Parse "(dest)" or "(dest \"title\")" starting at the '(' index.
// Returns {dest, title, end} (end = index just past ')') or null.
function parseLinkDest(s, i) {
  let j = i + 1;
  const skipWs = () => { while (j < s.length && /\s/.test(s[j])) j++; };
  skipWs();
  let dest = '';
  if (s[j] === '<') {
    const close = s.indexOf('>', j + 1);
    if (close === -1) return null;
    dest = s.slice(j + 1, close);
    if (dest.includes('\n')) return null;
    j = close + 1;
  } else {
    let depth = 0;
    const start = j;
    while (j < s.length) {
      const c = s[j];
      if (c === '\\' && j + 1 < s.length) { j += 2; continue; }
      if (/\s/.test(c)) break;
      if (c === '(') depth++;
      if (c === ')') { if (depth === 0) break; depth--; }
      j++;
    }
    dest = s.slice(start, j).replace(/\\([!-/:-@\[-`{-~])/g, '$1');
  }
  skipWs();
  let title = null;
  if (j < s.length && (s[j] === '"' || s[j] === "'" || s[j] === '(')) {
    const open = s[j];
    const closeCh = open === '(' ? ')' : open;
    let k = j + 1;
    let val = '';
    let ok = false;
    while (k < s.length) {
      if (s[k] === '\\' && k + 1 < s.length) { val += s[k + 1]; k += 2; continue; }
      if (s[k] === closeCh) { ok = true; break; }
      if (open !== '(' && s[k] === '\n') break;
      val += s[k]; k++;
    }
    if (!ok) return null;
    title = val;
    j = k + 1;
    skipWs();
  }
  if (s[j] !== ')') return null;
  return { dest, title, end: j + 1 };
}

function emOpenerOk(s, i, marker) {
  const after = s[i + marker.length];
  if (after === undefined || /\s/.test(after)) return false;
  if (marker[0] === '_') {
    const before = s[i - 1];
    if (before !== undefined && /[A-Za-z0-9]/.test(before)) return false;
  }
  return true;
}

function findEmCloser(s, from, marker) {
  let j = from;
  while (j < s.length) {
    const c = s[j];
    if (c === '\\') { j += 2; continue; }
    if (c === '`') {
      const run = runLen(s, j, '`');
      const cl = findCodeClose(s, j + run, run);
      j = cl === -1 ? j + run : cl + run;
      continue;
    }
    if (marker === '*' && c === '*' && s[j + 1] === '*') { j += 2; continue; }
    if (s.startsWith(marker, j)) {
      const prevCh = s[j - 1];
      if (prevCh !== undefined && !/\s/.test(prevCh) && j > from) {
        if (marker[0] === '_') {
          const afterCh = s[j + marker.length];
          if (afterCh !== undefined && /[A-Za-z0-9]/.test(afterCh)) { j += marker.length; continue; }
        }
        return j;
      }
    }
    j++;
  }
  return -1;
}

function renderRun(s, ctx, mode, inLink) {
  const html = mode === 'html';
  let out = '';
  let buf = '';
  const flush = () => {
    if (!buf) return;
    if (html) out += buf.split(/ {2,}\n/).map(escapeHtml).join('<br>\n');
    else out += buf.replace(/ {2,}\n/g, '\n');
    buf = '';
  };
  let i = 0;
  while (i < s.length) {
    const c = s[i];
    // (a) code spans first: no parsing inside.
    if (c === '`') {
      const run = runLen(s, i, '`');
      const close = findCodeClose(s, i + run, run);
      if (close !== -1) {
        flush();
        let content = s.slice(i + run, close);
        if (content.length >= 2 && content.startsWith(' ') && content.endsWith(' ') && content.trim() !== '') {
          content = content.slice(1, -1);
        }
        content = content.replace(/\n/g, ' ');
        out += html ? `<code>${escapeHtml(content)}</code>` : content;
        i = close + run;
      } else { buf += '`'.repeat(run); i += run; }
      continue;
    }
    // Backslash: hard break before a newline, else a literal punctuation.
    if (c === '\\') {
      const next = s[i + 1];
      if (next === '\n') { flush(); out += html ? '<br>\n' : '\n'; i += 2; continue; }
      if (next !== undefined && PUNCT.test(next)) { buf += next; i += 2; continue; }
      buf += c; i++; continue;
    }
    // (b) images.
    if (c === '!' && s[i + 1] === '[') {
      const closeB = findClosingBracket(s, i + 1);
      const parsed = closeB !== -1 && s[closeB + 1] === '(' ? parseLinkDest(s, closeB + 1) : null;
      if (parsed) {
        flush();
        const alt = s.slice(i + 2, closeB);
        if (html) {
          if (ctx && typeof ctx.renderImage === 'function') {
            out += ctx.renderImage({ alt, ref: parsed.dest, title: parsed.title });
          } else {
            out += `<img src="${escapeHtml(parsed.dest)}" alt="${escapeHtml(alt)}"`
              + (parsed.title != null ? ` title="${escapeHtml(parsed.title)}"` : '') + '>';
          }
        } else out += renderRun(alt, ctx, mode, true);
        i = parsed.end; continue;
      }
      buf += c; i++; continue;
    }
    // (c) links; reference-style links stay visible source text.
    if (c === '[') {
      if (inLink) { buf += c; i++; continue; }
      const closeB = findClosingBracket(s, i);
      if (closeB === -1) { buf += c; i++; continue; }
      const parsed = s[closeB + 1] === '(' ? parseLinkDest(s, closeB + 1) : null;
      if (parsed) {
        flush();
        const inner = renderRun(s.slice(i + 1, closeB), ctx, mode, true);
        out += html && hrefAllowed(parsed.dest) ? anchorHtml(parsed.dest, parsed.title, inner) : inner;
        i = parsed.end; continue;
      }
      let end = closeB + 1;
      if (s[end] === '[') {
        const cb2 = findClosingBracket(s, end);
        if (cb2 !== -1) end = cb2 + 1;
      }
      buf += s.slice(i, end);
      i = end; continue;
    }
    // (d) angle autolinks.
    if (c === '<') {
      const m = /^<((?:https?|mailto):[^\s<>]+)>/i.exec(s.slice(i));
      if (m) {
        flush();
        const url = m[1];
        out += html ? anchorHtml(url, null, escapeHtml(url)) : url;
        i += m[0].length; continue;
      }
      buf += c; i++; continue;
    }
    // (d) bare URLs in prose.
    if (c === 'h' && !inLink && (s.startsWith('http://', i) || s.startsWith('https://', i))
        && (i === 0 || !/[A-Za-z0-9/=_-]/.test(s[i - 1]))) {
      const m = /^https?:\/\/[^\s<>\[\]"'`]+/.exec(s.slice(i));
      if (m) {
        let url = m[0];
        while (url.length && /[.,;:!?]$/.test(url)) url = url.slice(0, -1);
        while (url.endsWith(')') && url.split(')').length - 1 > url.split('(').length - 1) url = url.slice(0, -1);
        if (url) {
          flush();
          out += html ? anchorHtml(url, null, escapeHtml(url)) : url;
          i += url.length; continue;
        }
      }
      buf += c; i++; continue;
    }
    // (e) strong / emphasis / strikethrough.
    const marker = s.startsWith('~~', i) ? '~~'
      : s.startsWith('**', i) ? '**'
      : s.startsWith('__', i) ? '__'
      : (c === '*' || c === '_') ? c : null;
    if (marker) {
      if (emOpenerOk(s, i, marker)) {
        const close = findEmCloser(s, i + marker.length, marker);
        if (close !== -1) {
          flush();
          const inner = renderRun(s.slice(i + marker.length, close), ctx, mode, inLink);
          if (html) {
            const tag = marker === '~~' ? 'del' : marker.length === 2 ? 'strong' : 'em';
            out += `<${tag}>${inner}</${tag}>`;
          } else out += inner;
          i = close + marker.length; continue;
        }
      }
      buf += marker; i += marker.length; continue;
    }
    // (g) plain text (hard breaks are applied when the buffer flushes).
    buf += c; i++;
  }
  flush();
  return out;
}

export function renderInline(text, ctx = {}) {
  return renderRun(String(text ?? ''), ctx, 'html', false);
}

// The text with inline markup removed: code spans keep their content,
// links keep their text, images keep their alt, emphasis markers drop.
export function plainText(text) {
  return renderRun(String(text ?? ''), {}, 'text', false);
}
