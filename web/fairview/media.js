// media.js — the Fair View's media rendering (WS-5, W9).
//
// Pictures render from the Store at true aspect; audio and video embed
// with native controls (DESIGN §5.4, §6.6). Nothing here ever stretches
// or squashes media: images carry width/height attributes when the
// resolver knows them, and fair.css enforces max-width:100%;height:auto.
//
// The Store seam (consumer side): ctx.resolveMedia(ref) returns null or
//   { kind: 'image'|'audio'|'video', url, alt?, width?, height? }
// A Markdown ref may be a Store reference (store:<file-id>) or an
// ordinary relative/absolute URL; the resolver decides Store refs.
// Unresolvable or non-Store refs fall back to a plain <img> on the ref.
//
// This module stands alone: vanilla ES module, no imports, no DOM.
// inline.js (W4) delegates images here via ctx.renderImage when provided.

function escapeAttr(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/"/g, '&quot;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function escapeText(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function dimAttrs(resolved) {
  let out = '';
  if (resolved.width != null && resolved.width !== '') out += ` width="${escapeAttr(resolved.width)}"`;
  if (resolved.height != null && resolved.height !== '') out += ` height="${escapeAttr(resolved.height)}"`;
  return out;
}

// resolveMedia(ref, ctx) -> the resolver's answer, or null.
// No resolver on ctx (or a resolver that answers undefined) means null:
// the caller falls back gracefully.
export function resolveMedia(ref, ctx) {
  if (ctx && typeof ctx.resolveMedia === 'function') {
    return ctx.resolveMedia(ref) ?? null;
  }
  return null;
}

// renderImage({alt, ref, title}, ctx) -> HTML string.
// The Markdown's alt wins over a resolver's alt when non-empty —
// the author's words stand.
export function renderImage({ alt, ref, title } = {}, ctx) {
  const mdAlt = alt ?? '';
  const resolved = resolveMedia(ref, ctx);
  if (resolved && resolved.url) {
    const altText = mdAlt !== '' ? mdAlt : (resolved.alt ?? '');
    if (resolved.kind === 'audio') {
      return `<audio controls src="${escapeAttr(resolved.url)}"></audio>`;
    }
    if (resolved.kind === 'video') {
      return `<video controls src="${escapeAttr(resolved.url)}"${dimAttrs(resolved)}></video>`;
    }
    if (resolved.kind === 'image') {
      let out = `<img src="${escapeAttr(resolved.url)}" alt="${escapeAttr(altText)}"${dimAttrs(resolved)}`;
      if (title != null && title !== '') out += ` title="${escapeAttr(title)}"`;
      out += ' loading="lazy">';
      return out;
    }
    // Unknown kind: fall through to the plain fallback below.
  }
  return `<img src="${escapeAttr(ref ?? '')}" alt="${escapeAttr(mdAlt)}">`;
}

// renderStandaloneImage({alt, ref, title}, ctx) -> the figure form for a
// paragraph that is only an image. The figcaption carries the alt text,
// and appears only when the alt is non-empty.
export function renderStandaloneImage({ alt, ref, title } = {}, ctx) {
  const inner = renderImage({ alt, ref, title }, ctx);
  const caption = (alt ?? '') !== '' ? `<figcaption>${escapeText(alt)}</figcaption>` : '';
  return `<figure class="fair-media">${inner}${caption}</figure>`;
}
