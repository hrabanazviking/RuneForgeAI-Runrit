# WS-4 — The Raw Bench: build contracts

*Coordinator's contract sheet for the WS-4 crew. Authority: DESIGN.md §5.3, §6.2, §6.4, §6.5, §8.1; FEATURE-MAP WS-4. Where this sheet and DESIGN.md disagree, DESIGN.md wins and the disagreement goes to SUPERVISION.md.*

## Laws of the bench (not negotiable)

1. **Raw is the default.** Every file opens in raw mode, unconditionally (DESIGN §6.2). The editor page served for `/file/<id>` is the raw bench; the fair view is WS-5's lens over the same document, never the opening state.
2. **Byte fidelity.** Raw mode changes nothing. The text model holds the file's exact bytes as a JS string: no newline normalisation, no trim, no re-encoding. Opening a file and touching nothing must leave its hash unmoved — this is an acceptance test, not a hope.
3. **Highlighting is paint.** The highlighter consumes line text and returns span ranges + classes. It never returns altered text. Property test: concatenating a line's span texts reproduces the line exactly.
4. **No hardcoded addresses, no secrets, no personal data** in any file or fixture. Fixtures are synthetic.
5. Vanilla ES modules, no framework, no CDN, no build step. Modules load in the browser as `<script type="module">` and in Node for tests.

## Layout (WS-4 territory)

- `web/rawbench/` — the bench modules + `bench.css` + the editor page `editor.html`.
- `tests/web/` — Node tests (`node --test`), fixtures in `tests/web/fixtures/`.
- Scoped `package.json` files (`"type": "module"`) live in `web/rawbench/` and `tests/web/`.

## Module contracts

### model.js — the text model
- `export class TextModel`
  - `new TextModel(text)` — stores `text` verbatim; builds a line index (offsets of line starts). Lines are split on `\n`; a `\r` before it stays part of the line's text (CRLF files stay CRLF, byte for byte).
  - `.text` — the current full text. Invariant: a fresh model's `.text` is `===` the constructor input.
  - `.lineCount`, `.lineStart(i)`, `.lineEnd(i)` (offset after the line's last char, before its `\n`), `.lineText(i)` (no terminator).
  - `.applyEdit({start, end, insert})` — replaces `[start,end)` with `insert`; records the inverse on the undo stack; clears the redo stack; updates the line index incrementally.
  - `.undo()` / `.redo()` — return `true` if something was undone/redone; deep history (no cap below 500).
  - `.offsetToLineCol(offset)` / `.lineColToOffset(line, col)`.
- Tests: fidelity round-trip on fixtures (LF, CRLF, no trailing newline, empty file, unicode/emoji, 10,000-line doc); edit/undo/redo sequences returning to the exact original string.

### highlight.js — Markdown paint
- `export function highlightLine(line, state)` → `{spans: [{start, end, cls}], state}` where `state` threads `{inFence, fenceChar, fenceLen, inFrontMatter, firstLine}` across lines; `export function highlightDocument(text)` → array of per-line span arrays (convenience over TextModel lines).
- Classes (from the mockup's vocabulary): `md-h` heading text, `md-mark` markers (heading #'s, list bullets, quote >, task boxes, hr), `md-code` inline code + fenced code content, `md-fence` fence delimiters, `md-em` emphasis markers+text and link text, `md-url` link/image URLs, `md-li` list markers. Front matter (--- ... --- at file head) fenced as `md-fence` region with content `md-mark`-dimmed.
- Restrained and structural per §6.4: inside a fence, everything is `md-code` except the delimiters. Emphasis markers dimmed = same class family; the words stand forward.
- Tests: span-concatenation property on every fixture line; fence state across lines; front matter only at the head; a line inside a fence containing '# not a heading' stays code.

### find.js — find & replace
- `export function findAll(text, query, opts)` → `{matches: [{start, end}], error: null|string}`; opts `{regex=false, caseSensitive=false, wholeWord=false}`. Plain mode escapes the query. Invalid regex returns `{matches: [], error}` — never throws.
- `export function replaceOne(text, match, replacement)` / `replaceAll(text, query, opts, replacement)` → `{text, count}`. In regex mode `$1`..`$9` and `$&` in the replacement are honoured.
- Match-count wording is the view's job; the engine returns exact counts (the UI shows *7 of 23* per §6.4).
- Tests: plain/regex/case/word modes, counts, group replacement, bad regex honesty, matches never overlap.

### outline.js — headings, breadcrumb, counts
- `export function parseHeadings(text)` → `[{level, text, line}]` — ATX (`#`..`######`, closing #'s stripped) and setext (===/--- underlines); headings inside fences or front matter are NOT headings.
- `export function buildTree(headings)` → nested `[{heading, children}]` tolerating skipped levels.
- `export function breadcrumbForLine(headings, line)` → array of heading texts from the root down to the heading governing `line` (the §6.4 crumb: *§ API › Tokens* — view joins with ›).
- `export function counts(text)` → `{words, lines, proseWords}` — proseWords excludes fenced code content and front matter.
- Tests: fence-blindness, setext, skipped levels, breadcrumb mid-document, prose-only count on a mixed fixture.

### carveword.js — the Carving word (DESIGN §8.1)
- Engine states (WS-2's vocabulary, consumed here): `settled | carving | dirty | held | two-carvers | failed`.
- `export const CARVE_STATES` and `export function wordFor(state, ctx={})` → `{tone, text}` with the §8.1 words verbatim:
  - settled → tone `moss`, text `Carved ᛫ ` + ctx.time (HH:MM:SS)
  - carving → tone `pulse`, text `Carving…`
  - dirty → tone `plain`, text `Carving soon…`
  - held → tone `gold`, text `Held in cache — will carve when the hall answers`
  - two-carvers → tone `gold`, text `Two carvers — see the Stone Row`
  - failed → tone `blood`, text `The carving failed — your words are held. Try again`
- `export class CarveWord` — constructed with a DOM-ish target `{setText(text), setTone(tone)}` (kept abstract for Node tests) and a state source `{getState(), subscribe(fn)}`; re-renders on every state change; an unknown state renders the `failed` wording (silence about the words' whereabouts is the one unforgivable state, §8.1).
- `export class FixtureSource` — a state source for pre-WS-2 development: holds a state, `set(state, ctx)` notifies subscribers. **Fixture-driven proof is prep, not the gate** — the real source is WS-2's engine when its gate passes.
- Tests: all six wordings exact, tone mapping, subscribe/render flow, unknown-state fallback.

## The WS-2 seam (until the engine gate passes)

The bench talks to the carving engine through one narrow seam: the editor calls `engine.noteEdit(text)` on change and renders engine states through CarveWord's source. WS-4 builds that seam against `FixtureSource` + these contracts; when WS-2 lands its engine, the seam is re-pointed and the Power Walk runs for real. Nothing in WS-4 may reach around the seam into storage.

## Acceptance — the Power Walk (FEATURE-MAP WS-4)

- Keyboard-only drive at speed (harness in wave 2: scripted chord walk over the real page).
- Open-touch-nothing hash test (model-level proof now; page-level at integration).
- 300-line and 10,000-line fixtures: render window stays bounded, typing latency measured in tests at the model/highlight level; page-level timing at integration.
