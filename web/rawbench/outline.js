// outline.js — headings, outline tree, breadcrumb, and counts for the Raw Bench.
// Contract: docs/ws4-contracts.md, "outline.js" section (DESIGN.md §6.4, §6.5).
// Vanilla ES module, no dependencies. Pure functions over a text string.
//
// Conventions (defined here, exercised by tests/web/outline.test.js):
// - `line` is a 0-based line index, matching the text model's line index.
//   Lines are split on '\n'; a trailing '\r' (CRLF) is ignored for parsing.
// - For a setext heading, `line` is the line of the heading TEXT, not of
//   its underline (so the underline line itself is governed by the heading).
// - Front matter exists only at the file head: line 0 is `---` AND a later
//   line closes it (`---` or `...`). Without a closing line there is no
//   front matter and the opening `---` is ordinary document content.
// - Line count (counts): an editor's count. Empty text = 0 lines;
//   otherwise text.split('\n').length, minus 1 when the text ends with
//   '\n' (a trailing newline terminates the last line, it does not start
//   a phantom new one).

const ATX_RE = /^ {0,3}(#{1,6})(?:[ \t]+(.*))?[ \t]*$/;
const ATX_CLOSING_RE = /[ \t]+#+[ \t]*$/;
const SETEXT_RE = /^ {0,3}(=+|-+)[ \t]*$/;
const FENCE_RE = /^ {0,3}(`{3,}|~{3,})(.*)$/;
const FRONT_OPEN_RE = /^---[ \t]*$/;
const FRONT_CLOSE_RE = /^(?:---|[.][.][.])[ \t]*$/;

function stripCR(line) {
  return line.endsWith('\r') ? line.slice(0, -1) : line;
}

// Index of the front-matter closing line, or -1 when the text has no
// (closed) front matter at its head.
function frontMatterEnd(lines) {
  if (lines.length < 2 || !FRONT_OPEN_RE.test(stripCR(lines[0]))) return -1;
  for (let i = 1; i < lines.length; i++) {
    if (FRONT_CLOSE_RE.test(stripCR(lines[i]))) return i;
  }
  return -1;
}

// Classify every line so parseHeadings and counts share one reading of
// fences and front matter and can never drift apart.
// Returns [{ kind }] with kind: 'frontmatter' | 'fence' | 'code' | 'text'.
// 'fence' lines are the ``` / ~~~ delimiters themselves; 'code' lines are
// fenced content between them.
function classifyLines(lines) {
  const fmEnd = frontMatterEnd(lines);
  const kinds = new Array(lines.length);
  let fence = null; // {char, len} while inside a fenced code block
  for (let i = 0; i < lines.length; i++) {
    if (i <= fmEnd) {
      kinds[i] = 'frontmatter';
      continue;
    }
    const raw = stripCR(lines[i]);
    const m = FENCE_RE.exec(raw);
    if (fence) {
      if (m && m[1][0] === fence.char && m[1].length >= fence.len && m[2].trim() === '') {
        kinds[i] = 'fence';
        fence = null;
      } else {
        kinds[i] = 'code';
      }
      continue;
    }
    if (m) {
      // A backtick fence's info string may not itself contain a backtick.
      if (m[1][0] === '`' && m[2].includes('`')) {
        kinds[i] = 'text';
        continue;
      }
      kinds[i] = 'fence';
      fence = { char: m[1][0], len: m[1].length };
      continue;
    }
    kinds[i] = 'text';
  }
  return kinds;
}

function wordCount(s) {
  const parts = s.split(/\s+/);
  let n = 0;
  for (const p of parts) if (p !== '') n++;
  return n;
}

export function parseHeadings(text) {
  const lines = text.split('\n');
  const kinds = classifyLines(lines);
  const headings = [];
  for (let i = 0; i < lines.length; i++) {
    if (kinds[i] !== 'text') continue;
    const raw = stripCR(lines[i]);
    const atx = ATX_RE.exec(raw);
    if (atx) {
      let headingText = atx[2] ?? '';
      headingText = headingText.replace(ATX_CLOSING_RE, '').trim();
      headings.push({ level: atx[1].length, text: headingText, line: i });
      continue;
    }
  }
  // Second pass for setext, merged in document order: a text line whose
  // following line is a setext underline (and which is not itself an ATX
  // heading, a blank line, or another underline) is a setext heading.
  const atxLines = new Set(headings.map((h) => h.line));
  const setext = [];
  for (let i = 0; i + 1 < lines.length; i++) {
    if (kinds[i] !== 'text' || kinds[i + 1] !== 'text') continue;
    if (atxLines.has(i)) continue;
    const raw = stripCR(lines[i]);
    if (raw.trim() === '') continue;
    if (SETEXT_RE.test(raw)) continue; // an underline is not its own heading text
    const under = SETEXT_RE.exec(stripCR(lines[i + 1]));
    if (!under) continue;
    setext.push({ level: under[1][0] === '=' ? 1 : 2, text: raw.trim(), line: i });
  }
  return headings.concat(setext).sort((a, b) => a.line - b.line);
}

export function buildTree(headings) {
  const roots = [];
  const stack = []; // nodes on the path to the current position
  for (const heading of headings) {
    const node = { heading, children: [] };
    while (stack.length > 0 && stack[stack.length - 1].heading.level >= heading.level) {
      stack.pop();
    }
    if (stack.length === 0) roots.push(node);
    else stack[stack.length - 1].children.push(node);
    stack.push(node);
  }
  return roots;
}

export function breadcrumbForLine(headings, line) {
  const stack = [];
  for (const heading of headings) {
    if (heading.line > line) break;
    while (stack.length > 0 && stack[stack.length - 1].level >= heading.level) {
      stack.pop();
    }
    stack.push(heading);
  }
  return stack.map((h) => h.text);
}

export function counts(text) {
  if (text === '') return { words: 0, lines: 0, proseWords: 0 };
  const rawLines = text.split('\n');
  const lineCount = text.endsWith('\n') ? rawLines.length - 1 : rawLines.length;
  const kinds = classifyLines(rawLines);
  let proseWords = 0;
  for (let i = 0; i < rawLines.length; i++) {
    if (kinds[i] === 'text') proseWords += wordCount(rawLines[i]);
  }
  return { words: wordCount(text), lines: lineCount, proseWords };
}
