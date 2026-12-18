import { test } from 'node:test';
import assert from 'node:assert/strict';
import { TextModel } from '../../web/rawbench/model.js';

const LF = 'alpha\nbeta\ngamma\n';
const CRLF = 'alpha\r\nbeta\r\ngamma\r\n';
const NO_TRAILING = 'alpha\nbeta\ngamma';
const EMPTY = '';
const UNICODE = 'héllo 🌍\nemoji 😀🎉 line\n日本語テスト\ncafé — naïve\n';
const BIG = Array.from({length: 10000}, (_, i) => `line ${i} synthetic content`).join('\n') + '\n';
const FIXTURES = { LF, CRLF, NO_TRAILING, EMPTY, UNICODE, BIG };

function naiveLines(text) {
  // split on \n only; \r retained
  const lines = text.split('\n');
  return lines;
}
function assertIndexMatches(model, label='') {
  const lines = naiveLines(model.text);
  assert.equal(model.lineCount, lines.length, `${label} lineCount`);
  let off = 0;
  for (let i = 0; i < lines.length; i++) {
    assert.equal(model.lineStart(i), off, `${label} lineStart ${i}`);
    assert.equal(model.lineEnd(i), off + lines[i].length, `${label} lineEnd ${i}`);
    assert.equal(model.lineText(i), lines[i], `${label} lineText ${i}`);
    off += lines[i].length + 1;
  }
}

for (const [name, content] of Object.entries(FIXTURES)) {
  test(`fidelity round-trip: ${name}`, () => {
    const m = new TextModel(content);
    assert.equal(m.text, content);
    assert.ok(m.text === content);
    assertIndexMatches(m, name);
  });
}

test('fresh model invariant: .text === constructor input for all fixtures', () => {
  for (const c of Object.values(FIXTURES)) assert.ok(new TextModel(c).text === c);
});

test('CRLF stays CRLF byte-for-byte, \\r is part of line text', () => {
  const m = new TextModel(CRLF);
  assert.equal(m.lineCount, 4);
  assert.equal(m.lineText(0), 'alpha\r');
  assert.equal(m.lineText(1), 'beta\r');
  assert.equal(m.lineStart(1), 7);
  assert.equal(m.lineEnd(0), 6);
  assert.equal(m.text, CRLF);
});

test('empty string: one empty line', () => {
  const m = new TextModel(EMPTY);
  assert.equal(m.lineCount, 1);
  assert.equal(m.lineStart(0), 0);
  assert.equal(m.lineEnd(0), 0);
  assert.equal(m.lineText(0), '');
  assert.deepEqual(m.offsetToLineCol(0), {line:0,col:0});
  assert.equal(m.lineColToOffset(0,0), 0);
});

test('no trailing newline: last line has content', () => {
  const m = new TextModel(NO_TRAILING);
  assert.equal(m.lineCount, 3);
  assert.equal(m.lineText(2), 'gamma');
  assert.equal(m.lineEnd(2), NO_TRAILING.length);
});

test('10,000-line doc index', () => {
  const m = new TextModel(BIG);
  assert.equal(m.lineCount, 10001);
  assert.equal(m.lineText(0), 'line 0 synthetic content');
  assert.equal(m.lineText(9999), 'line 9999 synthetic content');
  assert.equal(m.lineText(10000), '');
  assertIndexMatches(m, 'BIG');
});

test('edit -> undo returns exact original, redo reapplies (LF)', () => {
  const m = new TextModel(LF);
  m.applyEdit({start:0,end:5,insert:'ALPHA'});
  assert.equal(m.text, 'ALPHA\nbeta\ngamma\n');
  assertIndexMatches(m);
  assert.equal(m.undo(), true);
  assert.equal(m.text, LF);
  assertIndexMatches(m);
  assert.equal(m.redo(), true);
  assert.equal(m.text, 'ALPHA\nbeta\ngamma\n');
});

test('edit -> undo returns exact original (CRLF, preserving \\r\\n)', () => {
  const m = new TextModel(CRLF);
  m.applyEdit({start:0,end:0,insert:'x\r\ny\r\n'});
  assert.notEqual(m.text, CRLF);
  assertIndexMatches(m);
  assert.equal(m.undo(), true);
  assert.equal(m.text, CRLF);
  assert.equal(m.redo(), true);
  assertIndexMatches(m);
  assert.equal(m.undo(), true);
  assert.equal(m.text, CRLF);
});

test('undo/redo on empty history return false', () => {
  const m = new TextModel(LF);
  assert.equal(m.undo(), false);
  assert.equal(m.redo(), false);
});

test('new edit clears redo stack', () => {
  const m = new TextModel('abc\n');
  m.applyEdit({start:0,end:1,insert:'x'});
  m.undo();
  m.applyEdit({start:0,end:1,insert:'y'});
  assert.equal(m.redo(), false);
  assert.equal(m.text, 'ybc\n');
});

test('line index correct after edits spanning lines', () => {
  const m = new TextModel(LF);
  // span lines 0-1
  m.applyEdit({start:2,end:9,insert:'XX\nYY\nZZ'});
  assertIndexMatches(m, 'spanning');
  // delete across lines including newlines
  m.applyEdit({start:1,end:12,insert:'q'});
  assertIndexMatches(m, 'delete-spanning');
  assert.equal(m.undo(), true); assertIndexMatches(m);
  assert.equal(m.undo(), true); assert.equal(m.text, LF); assertIndexMatches(m);
});

test('insert newline / delete newline updates index', () => {
  const m = new TextModel('abcd');
  m.applyEdit({start:2,end:2,insert:'\n'});
  assert.equal(m.lineCount, 2); assert.equal(m.lineText(0),'ab'); assert.equal(m.lineText(1),'cd');
  m.applyEdit({start:2,end:3,insert:''});
  assert.equal(m.text,'abcd'); assert.equal(m.lineCount,1);
});

test('edit at EOF and at line starts', () => {
  const m = new TextModel(NO_TRAILING);
  m.applyEdit({start:m.text.length,end:m.text.length,insert:'\ndelta'});
  assertIndexMatches(m); assert.equal(m.lineText(3),'delta');
  m.applyEdit({start:m.lineStart(1),end:m.lineStart(1),insert:'inserted\n'});
  assertIndexMatches(m); assert.equal(m.lineText(1),'inserted');
  while(m.undo()) {}
  assert.equal(m.text, NO_TRAILING);
});

test('offset <-> line/col round-trips for all offsets in fixtures', () => {
  for (const [name, content] of Object.entries(FIXTURES)) {
    if (name==='BIG') continue; // sampled below
    const m = new TextModel(content);
    for (let off=0; off<=content.length; off++) {
      const {line,col} = m.offsetToLineCol(off);
      // offset at a \\n: col points at terminator, round-trip must hold
      assert.equal(m.lineColToOffset(line,col), off, `${name} off ${off}`);
    }
    for (let line=0; line<m.lineCount; line++) {
      for (let col=0; col<=m.lineText(line).length; col++) {
        const off = m.lineColToOffset(line,col);
        assert.deepEqual(m.offsetToLineCol(off), {line,col}, `${name} ${line}:${col}`);
      }
    }
  }
});

test('offset <-> line/col round-trips sampled on 10,000-line doc', () => {
  const m = new TextModel(BIG);
  for (let off=0; off<=BIG.length; off+=997) {
    const {line,col} = m.offsetToLineCol(off);
    assert.equal(m.lineColToOffset(line,col), off);
  }
  assert.deepEqual(m.offsetToLineCol(BIG.length), {line:10000,col:0});
  assert.equal(m.lineColToOffset(9999,0), m.lineStart(9999));
});

test('known offsetToLineCol values', () => {
  const m = new TextModel(LF); // alpha\\n beta\\n gamma\\n
  assert.deepEqual(m.offsetToLineCol(0), {line:0,col:0});
  assert.deepEqual(m.offsetToLineCol(5), {line:0,col:5});
  assert.deepEqual(m.offsetToLineCol(6), {line:1,col:0});
  assert.deepEqual(m.offsetToLineCol(11), {line:2,col:0});
  assert.equal(m.lineColToOffset(1,2), 8);
  assert.equal(m.lineColToOffset(2,5), 16);
});

test('unicode/emoji offsets are JS string (UTF-16) offsets', () => {
  const m = new TextModel(UNICODE);
  assertIndexMatches(m);
  for (let off=0; off<=UNICODE.length; off++) {
    const {line,col}=m.offsetToLineCol(off);
    assert.equal(m.lineColToOffset(line,col), off);
  }
  const s = m.lineText(1);
  m.applyEdit({start:0,end:0,insert:'😀'});
  assertIndexMatches(m);
  assert.equal(m.undo(), true); assert.equal(m.text, UNICODE);
});

test('deep undo/redo: 600 edits', () => {
  const m = new TextModel('start\n');
  const original = m.text;
  for (let i=0;i<600;i++) m.applyEdit({start:m.text.length,end:m.text.length,insert:`x${i}\n`});
  const after = m.text;
  assertIndexMatches(m, 'after 600');
  for (let i=0;i<600;i++) assert.equal(m.undo(), true);
  assert.equal(m.text, original);
  assert.equal(m.undo(), false);
  for (let i=0;i<600;i++) assert.equal(m.redo(), true);
  assert.equal(m.text, after);
  assertIndexMatches(m, 'after redo 600');
});

test('randomised edits vs naive index + full undo (deterministic seed)', () => {
  // simple LCG for determinism
  let seed = 42;
  const rand = (n) => { seed = (seed*1103515245+12345)%2147483648; return seed % n; };
  const alphabet = 'ab\n\r\nxyz 😀';
  let expected = 'seed line\nsecond\r\nthird';
  const m = new TextModel(expected);
  const history = [expected];
  for (let step=0; step<200; step++) {
    const start = rand(expected.length+1);
    const end = Math.min(expected.length, start + rand(10));
    let insert=''; const ilen=rand(12); for(let k=0;k<ilen;k++) insert+=alphabet[rand(alphabet.length)];
    // avoid splitting a surrogate pair in insert generation is fine: alphabet iteration by code unit via index may split emoji — that still must round-trip as JS string; index uses code units consistently.
    m.applyEdit({start,end,insert});
    expected = expected.slice(0,start)+insert+expected.slice(end);
    history.push(expected);
    assert.equal(m.text, expected, `step ${step}`);
    assertIndexMatches(m, `step ${step}`);
  }
  for (let step=199; step>=0; step--) { assert.equal(m.undo(), true); assert.equal(m.text, history[step]); assertIndexMatches(m); }
  assert.equal(m.undo(), false);
});

test('invalid arguments throw', () => {
  const m = new TextModel(LF);
  assert.throws(()=>m.applyEdit({start:5,end:2,insert:''}), RangeError);
  assert.throws(()=>m.applyEdit({start:-1,end:0,insert:''}), RangeError);
  assert.throws(()=>m.applyEdit({start:0,end:9999,insert:''}), RangeError);
  assert.throws(()=>m.lineStart(99), RangeError);
  assert.throws(()=>m.offsetToLineCol(9999), RangeError);
  assert.throws(()=>m.lineColToOffset(0,9999), RangeError);
});

// ---- transact (WS-4 instruments slice) -----------------------------------
test('transact: many edits become ONE undo unit; redo reapplies in order', () => {
  const m = new TextModel('aa bb cc');
  m.transact(() => {
    m.applyEdit({ start: 6, end: 8, insert: 'CC' });
    m.applyEdit({ start: 3, end: 5, insert: 'BB' });
    m.applyEdit({ start: 0, end: 2, insert: 'AA' });
  });
  assert.equal(m.text, 'AA BB CC');
  assertIndexMatches(m);
  assert.equal(m.undo(), true);
  assert.equal(m.text, 'aa bb cc');
  assert.equal(m.undo(), false);
  assert.equal(m.redo(), true);
  assert.equal(m.text, 'AA BB CC');
  assert.equal(m.redo(), false);
});

test('transact: edits outside a transaction stay separate units', () => {
  const m = new TextModel('xy');
  m.applyEdit({ start: 2, end: 2, insert: '1' });
  m.transact(() => {
    m.applyEdit({ start: 3, end: 3, insert: '2' });
    m.applyEdit({ start: 4, end: 4, insert: '3' });
  });
  assert.equal(m.text, 'xy123');
  assert.equal(m.undo(), true);
  assert.equal(m.text, 'xy1');
  assert.equal(m.undo(), true);
  assert.equal(m.text, 'xy');
  assert.equal(m.undo(), false);
});

test('transact: nested transact joins the outer unit', () => {
  const m = new TextModel('base');
  m.transact(() => {
    m.applyEdit({ start: 4, end: 4, insert: '-a' });
    m.transact(() => {
      m.applyEdit({ start: 6, end: 6, insert: '-b' });
      m.transact(() => m.applyEdit({ start: 8, end: 8, insert: '-c' }));
    });
  });
  assert.equal(m.text, 'base-a-b-c');
  assert.equal(m.undo(), true);
  assert.equal(m.text, 'base');
  assert.equal(m.undo(), false);
  assert.equal(m.redo(), true);
  assert.equal(m.text, 'base-a-b-c');
});

test('transact: exception inside fn still closes the unit with what applied', () => {
  const m = new TextModel('keep');
  assert.throws(() => m.transact(() => {
    m.applyEdit({ start: 4, end: 4, insert: '!' });
    m.applyEdit({ start: 5, end: 5, insert: '?' });
    throw new Error('boom');
  }), /boom/);
  assert.equal(m.text, 'keep!?');
  assert.equal(m.undo(), true);
  assert.equal(m.text, 'keep');
  assert.equal(m.undo(), false);
});

test('transact: empty transaction records no undo unit; return value passes through', () => {
  const m = new TextModel('same');
  assert.equal(m.transact(() => 42), 42);
  assert.equal(m.undo(), false);
  assert.equal(m.text, 'same');
});

test('transact: a transaction clears the redo stack like any edit', () => {
  const m = new TextModel('abc');
  m.applyEdit({ start: 0, end: 1, insert: 'x' });
  m.undo();
  m.transact(() => m.applyEdit({ start: 0, end: 1, insert: 'y' }));
  assert.equal(m.redo(), false);
  assert.equal(m.text, 'ybc');
});
