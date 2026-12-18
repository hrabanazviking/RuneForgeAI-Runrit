import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolveMedia, renderImage, renderStandaloneImage } from '../../../web/fairview/media.js';

// Synthetic fixtures only: store: refs and example.invalid hosts.
const imgCtx = { resolveMedia: (ref) => ref === 'store:img-1' ? { kind: 'image', url: 'https://example.invalid/store/img-1.png', width: 640, height: 480, alt: 'resolver alt' } : null };
const imgBareCtx = { resolveMedia: (ref) => ref === 'store:img-2' ? { kind: 'image', url: 'https://example.invalid/store/img-2.png' } : null };
const audioCtx = { resolveMedia: (ref) => ref === 'store:aud-1' ? { kind: 'audio', url: 'https://example.invalid/store/aud-1.mp3' } : null };
const videoCtx = { resolveMedia: (ref) => ref === 'store:vid-1' ? { kind: 'video', url: 'https://example.invalid/store/vid-1.mp4', width: 1280, height: 720 } : null };
const videoBareCtx = { resolveMedia: (ref) => ref === 'store:vid-2' ? { kind: 'video', url: 'https://example.invalid/store/vid-2.mp4' } : null };
const missCtx = { resolveMedia: () => null };

test('resolveMedia: hit passes the resolver answer through', () => {
  assert.deepEqual(resolveMedia('store:img-1', imgCtx), { kind: 'image', url: 'https://example.invalid/store/img-1.png', width: 640, height: 480, alt: 'resolver alt' });
});
test('resolveMedia: miss is null', () => {
  assert.equal(resolveMedia('store:nope', imgCtx), null);
  assert.equal(resolveMedia('store:x', missCtx), null);
});
test('resolveMedia: no resolver on ctx is null; undefined answer is null', () => {
  assert.equal(resolveMedia('store:img-1', {}), null);
  assert.equal(resolveMedia('store:img-1', undefined), null);
  assert.equal(resolveMedia('store:img-1', { resolveMedia: () => undefined }), null);
});

test('renderImage: resolved image carries dims, title and lazy loading', () => {
  assert.equal(renderImage({ alt: 'A longship', ref: 'store:img-1', title: 'The ship' }, imgCtx),
    '<img src="https://example.invalid/store/img-1.png" alt="A longship" width="640" height="480" title="The ship" loading="lazy">');
});
test('renderImage: width/height and title absent when not known/given', () => {
  assert.equal(renderImage({ alt: 'Bare', ref: 'store:img-2' }, imgBareCtx),
    '<img src="https://example.invalid/store/img-2.png" alt="Bare" loading="lazy">');
});
test('renderImage: Markdown alt beats resolver alt; resolver alt fills an empty Markdown alt', () => {
  assert.match(renderImage({ alt: 'Mine', ref: 'store:img-1' }, imgCtx), /alt="Mine"/);
  assert.match(renderImage({ alt: '', ref: 'store:img-1' }, imgCtx), /alt="resolver alt"/);
});
test('renderImage: audio shape is native controls on the resolved url', () => {
  assert.equal(renderImage({ alt: 'A chant', ref: 'store:aud-1' }, audioCtx),
    '<audio controls src="https://example.invalid/store/aud-1.mp3"></audio>');
});
test('renderImage: video shape carries dims when known, none when not', () => {
  assert.equal(renderImage({ alt: 'A sail', ref: 'store:vid-1' }, videoCtx),
    '<video controls src="https://example.invalid/store/vid-1.mp4" width="1280" height="720"></video>');
  assert.equal(renderImage({ alt: 'A sail', ref: 'store:vid-2' }, videoBareCtx),
    '<video controls src="https://example.invalid/store/vid-2.mp4"></video>');
});
test('renderImage: unresolved Store ref falls back to a plain img on the ref', () => {
  assert.equal(renderImage({ alt: 'Lost', ref: 'store:gone' }, missCtx), '<img src="store:gone" alt="Lost">');
});
test('renderImage: ordinary URL with no resolver falls back gracefully', () => {
  assert.equal(renderImage({ alt: 'Local pic', ref: 'pics/ship.png' }, {}), '<img src="pics/ship.png" alt="Local pic">');
  assert.equal(renderImage({ alt: 'Remote', ref: 'https://example.invalid/x.jpg' }), '<img src="https://example.invalid/x.jpg" alt="Remote">');
});
test('renderImage: a quote in the alt cannot break out of the attribute', () => {
  const out = renderImage({ alt: 'a "quoted" <tag> & co', ref: 'store:img-2' }, imgBareCtx);
  assert.equal(out, '<img src="https://example.invalid/store/img-2.png" alt="a &quot;quoted&quot; &lt;tag&gt; &amp; co" loading="lazy">');
  assert.ok(!out.includes('alt="a "'));
});
test('renderImage: escaping covers the fallback src and title too', () => {
  assert.equal(renderImage({ alt: 'x', ref: 'a"b.png' }, {}), '<img src="a&quot;b.png" alt="x">');
  assert.match(renderImage({ alt: 'x', ref: 'store:img-2', title: 't "q"' }, imgBareCtx), /title="t &quot;q&quot;"/);
});

test('renderStandaloneImage: figure with figcaption when alt is non-empty', () => {
  assert.equal(renderStandaloneImage({ alt: 'The ship', ref: 'store:img-1' }, imgCtx),
    '<figure class="fair-media"><img src="https://example.invalid/store/img-1.png" alt="The ship" width="640" height="480" loading="lazy"><figcaption>The ship</figcaption></figure>');
});
test('renderStandaloneImage: no figcaption when alt is empty', () => {
  const out = renderStandaloneImage({ alt: '', ref: 'store:img-2' }, imgBareCtx);
  assert.ok(out.startsWith('<figure class="fair-media">'));
  assert.ok(!out.includes('<figcaption>'));
});
test('renderStandaloneImage: caption text is escaped as text', () => {
  const out = renderStandaloneImage({ alt: 'a <b> & c', ref: 'x.png' }, {});
  assert.ok(out.includes('<figcaption>a &lt;b&gt; &amp; c</figcaption>'));
});

const css = readFileSync(new URL('../../../web/fairview/fair.css', import.meta.url), 'utf8');
test('fair.css: carries the §4.1 token values scoped under .fair', () => {
  for (const token of ['--ink:#17141f', '--ink-soft:#4a4358', '--ground:#ece7db', '--page:#fbf9f4', '--violet:#5b2ea6', '--violet-deep:#3d1d73', '--silver:#c9c4d4', '--silver-dark:#8b8499', '--gold:#b98a2f', '--blood:#a31621', '--moss:#3e6b34', '--night:#100d18']) {
    assert.ok(css.includes(token), token);
  }
  assert.match(css, /\.fair\s*\{/);
});
test('fair.css: carved-serif stack, reading measure, true-aspect media rules', () => {
  assert.ok(css.includes('"Cinzel",Georgia,"Times New Roman",serif'));
  assert.ok(css.includes('max-width:72ch'));
  assert.ok(css.includes('.fair .fair-media img{max-width:100%;height:auto}'));
  assert.ok(css.includes('.fair img{max-width:100%;height:auto}'));
});
test('fair.css: reduced-motion block stills transitions; mode-fade is 150ms', () => {
  assert.ok(css.includes('@media (prefers-reduced-motion:reduce)'));
  assert.ok(css.includes('transition:none !important'));
  assert.ok(css.includes('transition:opacity 150ms ease'));
});
test('fair.css: required blocks present; nothing fetched', () => {
  for (const sel of ['.fair .fairchip', '.fair .front-matter', '.fair .src-anchor', '@media (max-width:900px)']) {
    assert.ok(css.includes(sel), sel);
  }
  assert.ok(!css.includes('url('));
  assert.ok(!css.includes('@import'));
});
