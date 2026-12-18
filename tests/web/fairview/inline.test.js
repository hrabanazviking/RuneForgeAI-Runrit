import { test } from 'node:test';
import assert from 'node:assert/strict';
import { escapeHtml, renderInline, plainText } from '../../../web/fairview/inline.js';

test('escapeHtml escapes & < > and double quote', () => {
  assert.equal(escapeHtml('a & <b> "c"'), 'a &amp; &lt;b&gt; &quot;c&quot;');
  assert.equal(escapeHtml('plain'), 'plain');
});

test('plain text is escaped', () => {
  assert.equal(renderInline('1 < 2 & 3 > 2'), '1 &lt; 2 &amp; 3 &gt; 2');
});

test('code span: no parsing inside, content escaped', () => {
  assert.equal(renderInline('`**not bold** <x>`'), '<code>**not bold** &lt;x&gt;</code>');
  assert.equal(renderInline('a `b` c'), 'a <code>b</code> c');
});

test('code span: double-backtick run holds a single backtick', () => {
  assert.equal(renderInline('``a ` b``'), '<code>a ` b</code>');
});

test('unmatched backtick stays literal', () => {
  assert.equal(renderInline('a `b'), 'a `b');
});

test('strong, emphasis, strikethrough', () => {
  assert.equal(renderInline('**bold**'), '<strong>bold</strong>');
  assert.equal(renderInline('__bold__'), '<strong>bold</strong>');
  assert.equal(renderInline('*it*'), '<em>it</em>');
  assert.equal(renderInline('_it_'), '<em>it</em>');
  assert.equal(renderInline('~~gone~~'), '<del>gone</del>');
});

test('nested emphasis inside strong works', () => {
  assert.equal(renderInline('**bold and *em* end**'), '<strong>bold and <em>em</em> end</strong>');
});

test('underscore emphasis does not fire intraword; asterisk may', () => {
  assert.equal(renderInline('foo_bar_baz'), 'foo_bar_baz');
  assert.equal(renderInline('foo*bar*baz'), 'foo<em>bar</em>baz');
});

test('unmatched emphasis markers stay literal', () => {
  assert.equal(renderInline('*foo'), '*foo');
  assert.equal(renderInline('a ** b'), 'a ** b');
});

test('link: http gets new tab and destination as hover title', () => {
  assert.equal(
    renderInline('[text](https://example.invalid/page)'),
    '<a href="https://example.invalid/page" title="https://example.invalid/page" target="_blank" rel="noopener noreferrer">text</a>');
});

test('link: explicit title wins; non-http links get no target', () => {
  assert.equal(
    renderInline('[t](https://example.invalid "Hint")'),
    '<a href="https://example.invalid" title="Hint" target="_blank" rel="noopener noreferrer">t</a>');
  assert.equal(renderInline('[t](/docs/x)'), '<a href="/docs/x" title="/docs/x">t</a>');
  assert.equal(renderInline('[t](#sec)'), '<a href="#sec" title="#sec">t</a>');
  assert.equal(renderInline('[t](./rel)'), '<a href="./rel" title="./rel">t</a>');
  assert.equal(renderInline('[t](../up)'), '<a href="../up" title="../up">t</a>');
  assert.equal(renderInline('[m](mailto:a@example.invalid)'), '<a href="mailto:a@example.invalid" title="mailto:a@example.invalid">m</a>');
  assert.equal(renderInline('[p](store:img/1)'), '<a href="store:img/1" title="store:img/1">p</a>');
});

test('link text is itself inline-rendered', () => {
  assert.equal(
    renderInline('[*em* text](https://example.invalid)'),
    '<a href="https://example.invalid" title="https://example.invalid" target="_blank" rel="noopener noreferrer"><em>em</em> text</a>');
});

test('dangerous hrefs render as plain text with no anchor', () => {
  assert.equal(renderInline('[click](javascript:alert(1))'), 'click');
  assert.equal(renderInline('[click](JaVaScRiPt:alert(1))'), 'click');
  assert.equal(renderInline('[click](data:text/html;base64,AAAA)'), 'click');
  assert.equal(renderInline('[click](vbscript:msgbox)'), 'click');
  assert.equal(renderInline('[click](file:///etc/passwd)'), 'click');
});

test('reference-style links stay visible source text', () => {
  assert.equal(renderInline('[text][ref]'), '[text][ref]');
  assert.equal(renderInline('[text]'), '[text]');
});

test('image: default rendering, attributes escaped', () => {
  assert.equal(renderInline('![a](https://example.invalid/i.png)'), '<img src="https://example.invalid/i.png" alt="a">');
  assert.equal(renderInline('![a](store:pic/1 "T")'), '<img src="store:pic/1" alt="a" title="T">');
});

test('image: ctx.renderImage delegate receives {alt, ref, title}', () => {
  let seen = null;
  const out = renderInline('![alt text](store:pic/9 "Cap")', {
    renderImage: (img) => { seen = img; return `<figure data-ref="${img.ref}">${img.alt}</figure>`; },
  });
  assert.deepEqual(seen, { alt: 'alt text', ref: 'store:pic/9', title: 'Cap' });
  assert.equal(out, '<figure data-ref="store:pic/9">alt text</figure>');
});

test('angle autolink', () => {
  assert.equal(
    renderInline('<https://example.invalid/x>'),
    '<a href="https://example.invalid/x" title="https://example.invalid/x" target="_blank" rel="noopener noreferrer">https://example.invalid/x</a>');
});

test('bare URL in prose becomes an anchor; trailing punctuation stays outside', () => {
  assert.equal(
    renderInline('see https://example.invalid/x, done'),
    'see <a href="https://example.invalid/x" title="https://example.invalid/x" target="_blank" rel="noopener noreferrer">https://example.invalid/x</a>, done');
});

test('bare URL is not linked inside a code span or a link href', () => {
  assert.equal(renderInline('`https://example.invalid`'), '<code>https://example.invalid</code>');
  const out = renderInline('[https://example.invalid](https://example.invalid)');
  assert.equal((out.match(/<a /g) || []).length, 1);
});

test('hard breaks: two trailing spaces or a backslash before the newline', () => {
  assert.equal(renderInline('a  \nb'), 'a<br>\nb');
  assert.equal(renderInline('a\\\nb'), 'a<br>\nb');
  assert.equal(renderInline('a \nb'), 'a \nb');
});

test('table-cell escape and backslash escapes of punctuation', () => {
  assert.equal(renderInline('a \\| b'), 'a | b');
  assert.equal(renderInline('\\*not em\\*'), '*not em*');
  assert.equal(renderInline('\\`x'), '`x');
  assert.equal(renderInline('\\[not a link'), '[not a link');
});

test('XSS: script markup in text is escaped', () => {
  const out = renderInline('<script>alert(1)</script>');
  assert.equal(out, '&lt;script&gt;alert(1)&lt;/script&gt;');
  assert.ok(!out.includes('<script>'));
});

test('XSS: quotes in an href cannot break out of the attribute', () => {
  const out = renderInline('[t](https://example.invalid/x"onmouseover="y)');
  assert.ok(out.includes('&quot;'));
  assert.ok(!out.includes('" onmouseover="'));
  assert.ok(!out.includes('onmouseover="y"'));
});

test('XSS: quotes in image alt cannot break out of the attribute', () => {
  const out = renderInline('![a " onerror="x](https://example.invalid/i.png)');
  assert.ok(out.includes('alt="a &quot; onerror=&quot;x"'));
  assert.ok(!out.includes('onerror="x"'));
});

test('plainText removes markup but keeps the words', () => {
  assert.equal(
    plainText('**bold** and [link](https://example.invalid) and ![alt](store:x) and `code` and ~~old~~'),
    'bold and link and alt and code and old');
  assert.equal(plainText('foo_bar_baz'), 'foo_bar_baz');
  assert.equal(plainText('*unmatched'), '*unmatched');
  assert.equal(plainText('<https://example.invalid/x>'), 'https://example.invalid/x');
  assert.equal(plainText('a \\| b'), 'a | b');
});
