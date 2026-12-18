// Rúnrit fair view — block parser core (WS-5 W1).
// Dependency-free ES module. Parses Markdown source into a block tree where
// every node carries srcLine/srcEnd (1-based, inclusive) into the source, so
// the renderer can anchor every fair-view block to its source line (DESIGN §6.6).
// Inline markdown is NOT parsed here: heading/paragraph text stays raw.

const plugins = [];

export function registerBlockPlugin(plugin) {
  if (!plugin || typeof plugin.name !== 'string' || !plugin.name) {
    throw new TypeError('block plugin needs a non-empty name');
  }
  if (typeof plugin.tryParse !== 'function') {
    throw new TypeError(`block plugin ${plugin.name} needs a tryParse function`);
  }
  plugins.push(plugin);
  return plugin;
}

export function getBlockPlugins() {
  return plugins.slice();
}

const clean = (line) => (line.endsWith('\r') ? line.slice(0, -1) : line);
const isBlank = (line) => /^[ \t]*$/.test(clean(line));

function fenceStart(line) {
  const m = /^ {0,3}(`{3,}|~{3,})([^`]*)$/.exec(clean(line));
  if (!m) return null;
  // A backtick fence's info string may not contain backticks (handled by the
  // regex); a tilde fence's info may. Re-check tilde case generically:
  return { char: m[1][0], len: m[1].length, info: m[2].trim() };
}

function tildeFenceStart(line) {
  const m = /^ {0,3}(~{3,})(.*)$/.exec(clean(line));
  return m ? { char: '~', len: m[1].length, info: m[2].trim() } : null;
}

function anyFenceStart(line) {
  return fenceStart(line) || tildeFenceStart(line);
}

function isFenceClose(line, char, len) {
  const m = /^ {0,3}(`+|~+)[ \t]*$/.exec(clean(line));
  return !!m && m[1][0] === char && m[1].length >= len;
}

function atxHeading(line) {
  const m = /^ {0,3}(#{1,6})(?:[ \t]+(.*))?[ \t]*$/.exec(clean(line));
  if (!m) return null;
  let text = (m[2] ?? '').trim();
  if (/^#+$/.test(text)) text = '';
  else text = text.replace(/[ \t]+#+$/, '').trim();
  return { depth: m[1].length, text };
}

function setextDepth(line) {
  const m = /^ {0,3}(=+|-+)[ \t]*$/.exec(clean(line));
  if (!m) return 0;
  return m[1][0] === '=' ? 1 : 2;
}

function isThematicBreak(line) {
  return /^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$/.test(clean(line));
}

const QUOTE_RE = /^ {0,3}>[ \t]?/;
const isQuoteLine = (line) => QUOTE_RE.test(clean(line));
const stripQuote = (line) => clean(line).replace(QUOTE_RE, '');

function frontMatterEnd(lines) {
  // lines[0] is the opening --- at document line 1; find the closing line.
  for (let j = 1; j < lines.length; j++) {
    const t = clean(lines[j]).trim();
    if (t === '---' || t === '...') return j;
  }
  return -1;
}

function parseBlocks(lines, firstLineNo, allowFrontMatter) {
  const children = [];
  const ctx = {
    firstLineNo,
    parseBlocks: (lineArray, lineNo) => parseBlocks(lineArray, lineNo ?? 1, false),
  };
  let i = 0;
  while (i < lines.length) {
    if (isBlank(lines[i])) { i++; continue; }
    const srcLine = firstLineNo + i;
    const line = lines[i];

    // Front matter: only at document line 1, only with a closing delimiter.
    if (allowFrontMatter && i === 0 && firstLineNo === 1 && clean(line).trim() === '---') {
      const end = frontMatterEnd(lines);
      if (end > 0) {
        children.push({ type: 'frontMatter', raw: lines.slice(1, end).join('\n'), srcLine, srcEnd: firstLineNo + end });
        i = end + 1;
        continue;
      }
    }

    // Fenced code: lines inside a fence are never anything else.
    const fence = anyFenceStart(line);
    if (fence) {
      let j = i + 1;
      while (j < lines.length && !isFenceClose(lines[j], fence.char, fence.len)) j++;
      const closed = j < lines.length;
      const content = lines.slice(i + 1, closed ? j : lines.length);
      const last = closed ? j : lines.length - 1;
      children.push({
        type: 'code',
        lang: fence.info ? fence.info.split(/\s+/)[0] : '',
        text: content.join('\n'),
        srcLine, srcEnd: firstLineNo + last,
      });
      i = closed ? j + 1 : lines.length;
      continue;
    }

    // Block plugins: after front matter + fence, before all other core blocks
    // and the paragraph fallback, in registration order.
    let consumed = false;
    // A thematic-break line is a break, never a list item (CommonMark gives
    // the break precedence) — plugins do not see it. (WS-5 integration fix.)
    const candidates = isThematicBreak(line) ? [] : plugins;
    for (const plugin of candidates) {
      const res = plugin.tryParse(lines, i, ctx);
      if (res && res.node && typeof res.next === 'number' && res.next > i && res.next <= lines.length) {
        const node = res.node;
        if (typeof node.srcLine !== 'number') node.srcLine = srcLine;
        if (typeof node.srcEnd !== 'number') node.srcEnd = firstLineNo + res.next - 1;
        children.push(node);
        i = res.next;
        consumed = true;
        break;
      }
    }
    if (consumed) continue;

    // ATX heading.
    const atx = atxHeading(line);
    if (atx) {
      children.push({ type: 'heading', depth: atx.depth, text: atx.text, srcLine, srcEnd: srcLine });
      i++;
      continue;
    }

    // Setext heading: a text line underlined by === or ---.
    if (i + 1 < lines.length) {
      const depth = setextDepth(lines[i + 1]);
      if (depth) {
        children.push({ type: 'heading', depth, text: clean(line).trim(), srcLine, srcEnd: srcLine + 1 });
        i += 2;
        continue;
      }
    }

    // Thematic break.
    if (isThematicBreak(line)) {
      children.push({ type: 'thematicBreak', srcLine, srcEnd: srcLine });
      i++;
      continue;
    }

    // Blockquote: consecutive > lines, recursively parsed with line numbers
    // preserved (inner line k is source line srcLine + k).
    if (isQuoteLine(line)) {
      let j = i;
      const inner = [];
      while (j < lines.length && isQuoteLine(lines[j])) { inner.push(stripQuote(lines[j])); j++; }
      children.push({
        type: 'blockquote',
        children: parseBlocks(inner, srcLine, false),
        srcLine, srcEnd: firstLineNo + j - 1,
      });
      i = j;
      continue;
    }

    // Paragraph fallback: consecutive non-blank lines until a blank line or
    // a line that starts another core block (fence / heading / quote / break).
    let j = i;
    const parts = [];
    while (j < lines.length && !isBlank(lines[j])) {
      if (j > i && (anyFenceStart(lines[j]) || atxHeading(lines[j]) || isQuoteLine(lines[j]) || isThematicBreak(lines[j]))) break;
      parts.push(lines[j]);
      j++;
    }
    children.push({ type: 'paragraph', text: parts.join('\n'), srcLine, srcEnd: firstLineNo + j - 1 });
    i = j;
  }
  return children;
}

export function parseDocument(text) {
  if (typeof text !== 'string') throw new TypeError('parseDocument expects a string');
  let lines = text.split('\n');
  // A trailing newline terminates the last line; it does not add a new one.
  if (text.endsWith('\n')) lines.pop();
  if (text === '') lines = [];
  return { type: 'document', children: parseBlocks(lines, 1, true) };
}

// Test seam (WS-5 integration): lets suites reset the registry between cases.
export function __resetBlockPlugins() { plugins.length = 0; }
