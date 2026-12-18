// Tests for web/rawbench/outline.js — WS-4 outline slice.
// All fixture content is generated inline here; synthetic only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parseHeadings, buildTree, breadcrumbForLine, counts } from '../../web/rawbench/outline.js';

const texts = (hs) => hs.map((h) => h.text);

test('ATX: levels, closing hashes stripped, text trimmed', () => {
  const doc = [
    '# Alpha ##',       // 0
    '',
    'body text',
    '##   Beta   ',     // 3
    '###### Deep ######', // 4
    '####### Not a heading (seven hashes)',
    '#NoSpace is not a heading',
  ].join('\n');
  assert.deepEqual(parseHeadings(doc), [
    { level: 1, text: 'Alpha', line: 0 },
    { level: 2, text: 'Beta', line: 3 },
    { level: 6, text: 'Deep', line: 4 },
  ]);
});

test('fence-blindness: # inside ``` and ~~~ fences is not a heading', () => {
  const doc = [
    '# Real',           // 0
    '',
    '```md',
    '# Fake',
    '## Also fake',
    '```',
    '',
    '## Real Two',      // 7
    '',
    '~~~~text',
    '# Tilde fake',
    '~~~~',
    '',
    '### Real Three',   // 13
  ].join('\n');
  assert.deepEqual(parseHeadings(doc), [
    { level: 1, text: 'Real', line: 0 },
    { level: 2, text: 'Real Two', line: 7 },
    { level: 3, text: 'Real Three', line: 13 },
  ]);
});

test('fence-blindness: a shorter closing fence does not close; unclosed fence swallows the rest', () => {
  const doc = ['```', '# fake', '``', '# still fake', '```', '# Real'].join('\n');
  assert.deepEqual(texts(parseHeadings(doc)), ['Real']);
  const unclosed = ['# Top', '', '```', '# swallowed'].join('\n');
  assert.deepEqual(texts(parseHeadings(unclosed)), ['Top']);
});

test('front-matter blindness: headings inside head front matter are not headings', () => {
  const doc = [
    '---',
    'title: Synthetic Fixture',
    '# Not a heading',
    '---',
    '# Real',           // 4
  ].join('\n');
  assert.deepEqual(parseHeadings(doc), [{ level: 1, text: 'Real', line: 4 }]);
});

test('front matter only at the file head: a later --- is not front matter', () => {
  const doc = ['# First', '', '---', '', '# After'].join('\n');
  assert.deepEqual(texts(parseHeadings(doc)), ['First', 'After']);
  // An unclosed opening --- is not front matter either.
  const unclosed = ['---', '# Still a heading'].join('\n');
  assert.deepEqual(texts(parseHeadings(unclosed)), ['Still a heading']);
});

test('setext: === is H1, --- is H2, heading line is the text line', () => {
  const doc = [
    'Title One',   // 0
    '=========',
    '',
    'Some text',
    '',
    'Title Two',   // 5
    '---------',
    '',
    '# ATX',       // 8
  ].join('\n');
  assert.deepEqual(parseHeadings(doc), [
    { level: 1, text: 'Title One', line: 0 },
    { level: 2, text: 'Title Two', line: 5 },
    { level: 1, text: 'ATX', line: 8 },
  ]);
});

test('setext: --- after a blank line is a rule, not an underline; setext inside a fence is blind', () => {
  const doc = ['Para', '', '---', '', '```', 'Fenced', '===', '```'].join('\n');
  assert.deepEqual(parseHeadings(doc), []);
});

test('buildTree: skipped levels nest under the nearest shallower ancestor', () => {
  const headings = [
    { level: 1, text: 'A', line: 0 },
    { level: 3, text: 'B', line: 2 },
    { level: 2, text: 'C', line: 4 },
    { level: 4, text: 'D', line: 6 },
    { level: 1, text: 'E', line: 8 },
  ];
  const shape = (nodes) => nodes.map((n) => [n.heading.text, shape(n.children)]);
  assert.deepEqual(shape(buildTree(headings)), [
    ['A', [['B', []], ['C', [['D', []]]]]],
    ['E', []],
  ]);
  assert.deepEqual(buildTree([]), []);
});

const CRUMB_DOC = [
  'preamble line',  // 0
  '# Root',         // 1
  '',
  'root body',      // 3
  '## Child',       // 4
  '',
  '### Deep',       // 6
  'deep body',      // 7
  '## Sibling',     // 8
  'sibling body',   // 9
  '# Second',       // 10
  'second body',    // 11
].join('\n');

test('breadcrumb: empty before the first heading (document start)', () => {
  const hs = parseHeadings(CRUMB_DOC);
  assert.deepEqual(breadcrumbForLine(hs, 0), []);
  assert.deepEqual(breadcrumbForLine([], 5), []);
});

test('breadcrumb: root, nested middle, sibling and new-root sections', () => {
  const hs = parseHeadings(CRUMB_DOC);
  assert.deepEqual(breadcrumbForLine(hs, 1), ['Root']);           // on the heading itself
  assert.deepEqual(breadcrumbForLine(hs, 3), ['Root']);           // root body
  assert.deepEqual(breadcrumbForLine(hs, 7), ['Root', 'Child', 'Deep']); // inside nested section
  assert.deepEqual(breadcrumbForLine(hs, 9), ['Root', 'Sibling']);       // sibling replaces Child/Deep
  assert.deepEqual(breadcrumbForLine(hs, 11), ['Second']);        // new root
});

test('breadcrumb: works over setext headings too', () => {
  const doc = ['Top', '===', 'body', 'Sub', '---', 'sub body'].join('\n');
  const hs = parseHeadings(doc);
  assert.deepEqual(breadcrumbForLine(hs, 2), ['Top']);
  assert.deepEqual(breadcrumbForLine(hs, 5), ['Top', 'Sub']);
});

// Mixed prose+code fixture, hand-computed:
//   line  0 '---'                                  1 word, front matter
//   line  1 'title: Alpha beta'                    3 words, front matter
//   line  2 'tags: gamma'                          2 words, front matter
//   line  3 '---'                                  1 word, front matter
//   line  4 '# Heading words here'                 4 words, prose
//   line  5 'Prose line has four words.'           5 words, prose
//   line  6 ''                                     0
//   line  7 '```js'                                1 word, fence delimiter
//   line  8 'const code words not counted here'    6 words, code
//   line  9 'more code'                            2 words, code
//   line 10 '```'                                  1 word, fence delimiter
//   line 11 ''                                     0
//   line 12 'Trailing prose two.'                  3 words, prose
// words total  = 1+3+2+1 +4+5 +1+6+2+1 +3 = 29
// proseWords   = 4+5+3 = 12  (front matter, fence delimiters and code excluded)
// lines        = 13
const MIXED = [
  '---',
  'title: Alpha beta',
  'tags: gamma',
  '---',
  '# Heading words here',
  'Prose line has four words.',
  '',
  '```js',
  'const code words not counted here',
  'more code',
  '```',
  '',
  'Trailing prose two.',
].join('\n');

test('counts: mixed prose+code fixture matches hand-computed numbers', () => {
  assert.deepEqual(counts(MIXED), { words: 29, lines: 13, proseWords: 12 });
  // A trailing newline terminates the last line; it invents no phantom line.
  assert.deepEqual(counts(MIXED + '\n'), { words: 29, lines: 13, proseWords: 12 });
});

test('counts: line-count definition on edge cases', () => {
  assert.deepEqual(counts(''), { words: 0, lines: 0, proseWords: 0 });
  assert.equal(counts('one').lines, 1);
  assert.equal(counts('one\n').lines, 1);
  assert.equal(counts('one\ntwo\n').lines, 2);
  assert.equal(counts('one\n\n').lines, 2);
  assert.equal(counts('\n').lines, 1);
  assert.equal(counts('  spaced   out  ').words, 2);
});

test('counts: tilde fence content excluded from proseWords but counted in words', () => {
  const doc = ['prose here', '~~~', 'code words galore', '~~~', 'back again'].join('\n');
  // words: 2 + 1 + 3 + 1 + 2 = 9; prose: 2 + 2 = 4; lines: 5
  assert.deepEqual(counts(doc), { words: 9, lines: 5, proseWords: 4 });
});
