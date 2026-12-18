// find.js — find & replace engine for the Raw Bench (WS-4).
// Vanilla ES module, no dependencies.
//
// findAll(text, query, opts) -> { matches: [{start, end}], error: null|string }
// replaceOne(text, match, replacement) -> { text, count }
// replaceAll(text, query, opts, replacement) -> { text, count }
// opts: { regex = false, caseSensitive = false, wholeWord = false }

const WORD_CHAR = /[A-Za-z0-9_]/;

function isWordChar(ch) {
  return ch !== undefined && ch !== null && ch !== '' && WORD_CHAR.test(ch);
}

function escapeRegExp(s) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function buildRegExp(query, opts) {
  const source = opts.regex ? query : escapeRegExp(query);
  const flags = opts.caseSensitive ? 'g' : 'gi';
  return new RegExp(source, flags);
}

function passesWholeWord(text, start, end) {
  const before = start > 0 ? text[start - 1] : '';
  const after = end < text.length ? text[end] : '';
  return !isWordChar(before) && !isWordChar(after);
}

// Internal search: returns { entries, error } where each entry carries
// { start, end, text, groups } for replacement expansion.
function search(text, query, opts) {
  const o = {
    regex: Boolean(opts && opts.regex),
    caseSensitive: Boolean(opts && opts.caseSensitive),
    wholeWord: Boolean(opts && opts.wholeWord),
  };
  if (query === '') {
    return { entries: [], error: null };
  }
  let re;
  try {
    re = buildRegExp(query, o);
  } catch (err) {
    return { entries: [], error: err && err.message ? String(err.message) : String(err) };
  }
  const entries = [];
  re.lastIndex = 0;
  let m;
  while ((m = re.exec(text)) !== null) {
    const start = m.index;
    const matched = m[0];
    const end = start + matched.length;
    if (!o.wholeWord || passesWholeWord(text, start, end)) {
      entries.push({ start, end, text: matched, groups: m.slice(1) });
    }
    if (matched.length === 0) {
      // Zero-width match: advance by one char so we never loop forever
      // and never emit the same empty match twice.
      re.lastIndex = start + 1;
      if (re.lastIndex > text.length) break;
    }
    // Safety guard against a non-advancing lastIndex.
    if (re.lastIndex <= start && matched.length !== 0) {
      re.lastIndex = start + 1;
    }
  }
  return { entries, error: null };
}

function expandReplacement(replacement, entry) {
  const groups = entry.groups || [];
  return replacement.replace(/\$([$&]|\d)/g, (whole, token) => {
    if (token === '$') return '$';
    if (token === '&') return entry.text;
    const n = Number(token);
    if (n >= 1 && n <= 9) {
      if (n <= groups.length) return groups[n - 1] ?? '';
      return whole;
    }
    return whole;
  });
}

export function findAll(text, query, opts = {}) {
  const t = text == null ? '' : String(text);
  const q = query == null ? '' : String(query);
  if (q === '') return { matches: [], error: null };
  const { entries, error } = search(t, q, opts || {});
  if (error !== null) return { matches: [], error };
  return { matches: entries.map(({ start, end }) => ({ start, end })), error: null };
}

export function replaceOne(text, match, replacement) {
  const t = text == null ? '' : String(text);
  const rep = replacement == null ? '' : String(replacement);
  if (!match || typeof match.start !== 'number' || typeof match.end !== 'number' ||
      match.start < 0 || match.end < match.start || match.end > t.length) {
    return { text: t, count: 0 };
  }
  const matchedText = t.slice(match.start, match.end);
  const groups = Array.isArray(match.groups) ? match.groups
    : Array.isArray(match.captures) ? match.captures : [];
  // $& always expands to the matched text; $1..$9 expand when the match
  // carries group info (groups/captures), otherwise they stay literal,
  // which is the honest behaviour for a bare {start, end} match.
  const expanded = expandReplacement(rep, { text: matchedText, groups });
  return { text: t.slice(0, match.start) + expanded + t.slice(match.end), count: 1 };
}

export function replaceAll(text, query, opts = {}, replacement = '') {
  const t = text == null ? '' : String(text);
  const q = query == null ? '' : String(query);
  const rep = replacement == null ? '' : String(replacement);
  // Support replaceAll(text, query, replacement) overload defensively.
  let o = opts || {};
  let r = rep;
  if (typeof opts === 'string' && replacement === '') {
    r = opts;
    o = {};
  }
  if (q === '') return { text: t, count: 0 };
  const { entries, error } = search(t, q, o);
  if (error !== null) return { text: t, count: 0 };
  if (entries.length === 0) return { text: t, count: 0 };
  const isRegex = Boolean(o.regex);
  let out = '';
  let cursor = 0;
  for (const entry of entries) {
    if (entry.start < cursor) continue;
    out += t.slice(cursor, entry.start);
    out += isRegex ? expandReplacement(r, entry) : r;
    cursor = entry.end;
  }
  out += t.slice(cursor);
  return { text: out, count: entries.length };
}
