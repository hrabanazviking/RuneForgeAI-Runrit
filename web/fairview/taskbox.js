// taskbox.js — the fair view's one sanctioned edit (DESIGN §6.6, §14 D1).
//
// The fair view is read-first. Its single sanctioned edit is checking a
// task-list box, which writes the x into the SOURCE and carves it. This
// module is that exception, built so it can never write blind: it computes
// an offset edit in the shape of WS-4's TextModel.applyEdit({start, end,
// insert}) and REFUSES — with a named reason — whenever the source no
// longer matches the anchor it was given. A stale anchor refuses; it does
// not hunt across lines.
//
// The anchor contract (WS-5 coordinator, with the lists plugin): a task
// item renders <input type="checkbox" class="task-box" data-src-line="N"
// data-check-col="C"> where srcLine is the item's 1-based source line and
// checkCol is the 0-based index, in that source line as written (excluding
// the trailing \n; a CRLF \r counts as a character of the line, matching
// WS-4's line model), of the character inside the task brackets.

function lineStarts(text) {
  const starts = [0];
  for (let i = 0; i < text.length; i++) {
    if (text[i] === '\n') starts.push(i + 1);
  }
  return starts;
}

// computeTaskToggle(text, srcLine, checkCol, wantChecked)
//   -> { ok: true, edit: {start, end, insert} }
//   -> { ok: false, reason: 'no-such-line' | 'already' | 'not-a-task-line' }
// Pure: never mutates text. The edit replaces exactly one character.
export function computeTaskToggle(text, srcLine, checkCol, wantChecked) {
  if (typeof text !== 'string') return { ok: false, reason: 'no-such-line' };
  const starts = lineStarts(text);
  const idx = srcLine - 1;
  if (idx < 0 || idx >= starts.length) return { ok: false, reason: 'no-such-line' };
  const start = starts[idx];
  let end = text.indexOf('\n', start);
  if (end === -1) end = text.length;
  const line = text.slice(start, end); // excludes \n; \r of a CRLF stays in the line

  // Decide at a candidate column. The character only counts when it sits
  // inside task brackets — a bare space in prose is not a task box.
  const decide = (col) => {
    if (line[col - 1] !== '[' || line[col + 1] !== ']') return null;
    const ch = line[col];
    if (ch === ' ' && wantChecked) {
      return { ok: true, edit: { start: start + col, end: start + col + 1, insert: 'x' } };
    }
    if ((ch === 'x' || ch === 'X') && !wantChecked) {
      return { ok: true, edit: { start: start + col, end: start + col + 1, insert: ' ' } };
    }
    if ((ch === ' ' && !wantChecked) || ((ch === 'x' || ch === 'X') && wantChecked)) {
      return { ok: false, reason: 'already' };
    }
    return null;
  };

  if (Number.isInteger(checkCol) && checkCol >= 0 && checkCol < line.length) {
    const r = decide(checkCol);
    if (r) return r;
  }
  // Self-heal WITHIN THE SAME LINE ONLY (e.g. the column drifted by a
  // marker-width change): the first task bracket on this line decides.
  const m = /\[[ xX]\]/.exec(line);
  if (m) {
    const r = decide(m.index + 1);
    if (r) return r;
  }
  return { ok: false, reason: 'not-a-task-line' };
}

// bindTaskBoxes(root, env) -> { destroy() }
// env = { getText() -> current source text,
//         applyEdit(edit) -> boolean,
//         noteCarved(),
//         onRefusal?(reason, input) }
// One delegated 'change' listener on root. On success the edit is applied
// and the carve noted; on any refusal the checkbox falls back to the
// source's truth and the refusal is reported — the box never lies.
export function bindTaskBoxes(root, env) {
  const onChange = (ev) => {
    const input = ev && ev.target;
    if (!input || !input.classList || !input.classList.contains('task-box')) return;
    const srcLine = parseInt(input.getAttribute('data-src-line'), 10);
    const checkCol = parseInt(input.getAttribute('data-check-col'), 10);
    const wantChecked = !!input.checked;
    const r = computeTaskToggle(env.getText(), srcLine, checkCol, wantChecked);
    if (r.ok && env.applyEdit(r.edit)) {
      env.noteCarved();
      return;
    }
    input.checked = !wantChecked;
    if (env.onRefusal) env.onRefusal(r.ok ? 'apply-failed' : r.reason, input);
  };
  root.addEventListener('change', onChange);
  return {
    destroy() {
      root.removeEventListener('change', onChange);
    },
  };
}
