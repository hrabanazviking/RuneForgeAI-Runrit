// model.js — the Raw Bench text model (WS-4)
// Verbatim storage: no newline normalisation, no trim, no re-encoding.
// Lines are split on \n only; a \r before it stays part of the line's text.
export class TextModel {
  constructor(text) {
    if (typeof text !== 'string') throw new TypeError('TextModel: text must be a string');
    this._text = text;
    this._lineStarts = [0];
    for (let i = 0; i < text.length; i++) {
      if (text.charCodeAt(i) === 10) this._lineStarts.push(i + 1);
    }
    // If text is empty, _lineStarts is [0] => 1 empty line, correct.
    // If text ends with \n, last start == text.length => trailing empty line.
    this._undoStack = [];
    this._redoStack = [];
    this._txnDepth = 0;
    this._txnOps = null;
  }
  get text() { return this._text; }
  get lineCount() { return this._lineStarts.length; }
  _checkLine(i) {
    if (!Number.isInteger(i) || i < 0 || i >= this._lineStarts.length) throw new RangeError(`line index out of range: ${i}`);
  }
  lineStart(i) { this._checkLine(i); return this._lineStarts[i]; }
  lineEnd(i) {
    this._checkLine(i);
    if (i < this._lineStarts.length - 1) return this._lineStarts[i + 1] - 1;
    return this._text.length;
  }
  lineText(i) { return this._text.slice(this.lineStart(i), this.lineEnd(i)); }
  offsetToLineCol(offset) {
    if (!Number.isInteger(offset) || offset < 0 || offset > this._text.length) throw new RangeError(`offset out of range: ${offset}`);
    // binary search: largest lineStart <= offset
    let lo = 0, hi = this._lineStarts.length - 1, ans = 0;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (this._lineStarts[mid] <= offset) { ans = mid; lo = mid + 1; } else { hi = mid - 1; }
    }
    return { line: ans, col: offset - this._lineStarts[ans] };
  }
  lineColToOffset(line, col) {
    this._checkLine(line);
    if (!Number.isInteger(col) || col < 0) throw new RangeError(`col out of range: ${col}`);
    const start = this._lineStarts[line];
    const end = this.lineEnd(line);
    const maxCol = end - start;
    if (col > maxCol) throw new RangeError(`col out of range: ${col} for line ${line} (max ${maxCol})`);
    return start + col;
  }
  // Internal splice that updates line index incrementally and returns removed text.
  _splice(start, end, insert) {
    const removed = this._text.slice(start, end);
    if (start === end && insert.length === 0) return removed;
    const startLine = this.offsetToLineCol(start).line;
    // endLine: line containing `end`. If end is at a line start and end>start, the char before belongs to previous line, but our offsetToLineCol maps a line-start offset to that new line. For index rebuild we need endLine as line containing position `end` in old text per that mapping, except when end == start (handled via startLine). Using offset mapping works for the algorithm below because segment extends to lineEnd(endLine).
    const endLine = this.offsetToLineCol(end).line;
    const oldEndLineEnd = this.lineEnd(endLine);
    const delta = insert.length - (end - start);
    const segStart = this._lineStarts[startLine];
    const segEndNew = oldEndLineEnd + delta; // exclusive, in new text coordinates (position of \n of endLine or EOF)
    this._text = this._text.slice(0, start) + insert + this._text.slice(end);
    // Scan new segment [segStart, segEndNew) for \n to build interior starts
    const interior = [];
    for (let i = segStart; i < segEndNew; i++) {
      if (this._text.charCodeAt(i) === 10) interior.push(i + 1);
    }
    const tailStarts = [];
    for (let i = endLine + 1; i < this._lineStarts.length; i++) tailStarts.push(this._lineStarts[i] + delta);
    // Note: interior starts that equal segEndNew+? : if segment ends with \n, its +1 == segEndNew+? Actually if last char is not in segment... segment excludes the \n at segEndNew, so an interior start == segEndNew would correspond to \n at segEndNew-1, which is valid and equals the next line's start (which is segEndNew? Wait next line start is old lineStart(endLine+1) shifted = (oldEndLineEnd+1)+delta = segEndNew+1). Hmm check: if \n is inside segment, start after it <= segEndNew. If that start == segEndNew, that means \n at segEndNew-1, but segEndNew is oldEndLineEnd+delta and oldEndLineEnd is before its \n, so a \n at segEndNew-1 would be... That can happen if insert/suffix contains \n at that position, then the following line starts at segEndNew, and the old tail start segEndNew+1 is a different line? No: suffix is up to oldEndLineEnd exclusive, so its last char position in new text is segEndNew-1. If that char is \n, then a new line starts at segEndNew, and the next old line starts at segEndNew+1 after its own \n? Wait oldEndLineEnd is position of endLine's \n (or EOF). If suffix ends with \n, that would mean endLine's content ends with... endLine content cannot contain \n. So suffix (part of endLine) contains no \n. Insert may contain \n, but if insert's last char is \n and suffix is empty, then start at segEndNew is valid and the following old line (starting segEndNew+1) is actually the line after a blank line? Let's reason: old: endLine content + \n at oldEndLineEnd. New: ... insert ending with \n + suffix(empty) + \n at segEndNew. So lines: line starting at segEndNew is empty line whose terminator is at segEndNew, then next line at segEndNew+1. So interior start segEndNew is correct and distinct from tail start segEndNew+1. Good, keep all interior.
    this._lineStarts = this._lineStarts.slice(0, startLine + 1).concat(interior, tailStarts);
    return removed;
  }
  applyEdit(edit) {
    if (!edit || typeof edit !== 'object') throw new TypeError('applyEdit: edit must be an object');
    const { start, end, insert } = edit;
    if (!Number.isInteger(start) || !Number.isInteger(end) || start < 0 || end < start || end > this._text.length) throw new RangeError(`applyEdit: invalid range [${start},${end}) for length ${this._text.length}`);
    if (typeof insert !== 'string') throw new TypeError('applyEdit: insert must be a string');
    const removed = this._splice(start, end, insert);
    const op = { start, removed, inserted: insert };
    if (this._txnDepth > 0) this._txnOps.push(op);
    else this._undoStack.push({ ops: [op] });
    this._redoStack.length = 0;
  }
  // transact(fn): every applyEdit inside fn is recorded as ONE undo unit.
  // Nested transact calls join the outer unit. An exception inside fn
  // still closes the unit with what was applied (the exception then
  // propagates). Undo of a unit reverses its ops in reverse order;
  // redo reapplies them in order. Returns fn's return value.
  transact(fn) {
    if (typeof fn !== 'function') throw new TypeError('transact: fn must be a function');
    if (this._txnDepth > 0) return fn();
    this._txnDepth = 1;
    this._txnOps = [];
    try {
      return fn();
    } finally {
      const ops = this._txnOps;
      this._txnOps = null;
      this._txnDepth = 0;
      if (ops.length > 0) this._undoStack.push({ ops });
    }
  }
  undo() {
    const unit = this._undoStack.pop();
    if (!unit) return false;
    const ops = unit.ops || [unit];
    for (let i = ops.length - 1; i >= 0; i--) {
      const op = ops[i];
      this._splice(op.start, op.start + op.inserted.length, op.removed);
    }
    this._redoStack.push(unit);
    return true;
  }
  redo() {
    const unit = this._redoStack.pop();
    if (!unit) return false;
    const ops = unit.ops || [unit];
    for (const op of ops) {
      this._splice(op.start, op.start + op.removed.length, op.inserted);
    }
    this._undoStack.push(unit);
    return true;
  }
}
