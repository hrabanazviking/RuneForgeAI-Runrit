// render.js — WS-5 fair view: AST -> HTML (DESIGN.md §6.6).
// Every rendered block carries its source anchor (data-src-line/data-src-end)
// and, except the thematic break, the ᚱ glyph that crosses back to raw mode
// at that exact line. Vanilla ES module, zero dependencies.
import { renderInline as defaultInline } from './inline.js';
import { getBlockPlugins } from './parse.js';

export function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function escapeAttr(value) {
  return escapeHtml(value).replace(/"/g, '&quot;');
}

export function glyph(node) {
  const n = node.srcLine;
  return `<span class="src-anchor" data-goto-line="${n}" title="Source line ${n}" aria-label="Go to source line ${n}" role="button" tabindex="0">\u16B1</span>`;
}

export function anchorAttrs(node) {
  const end = node.srcEnd ?? node.srcLine;
  return ` data-src-line="${node.srcLine}" data-src-end="${end}"`;
}

function inlineOf(ctx) {
  return (ctx && ctx.renderInline) || defaultInline;
}

function pluginApi(ctx) {
  return {
    renderBlocks,
    renderInline: inlineOf(ctx),
    glyph,
    anchorAttrs,
  };
}

function renderViaPlugin(node, ctx) {
  let plugins = [];
  try { plugins = getBlockPlugins() || []; } catch { plugins = []; }
  for (const plugin of plugins) {
    if (!plugin || typeof plugin.render !== 'function') continue;
    const matches =
      plugin.name === node.type ||
      plugin.nodeType === node.type ||
      plugin.type === node.type;
    if (!matches) continue;
    const out = plugin.render(node, ctx, pluginApi(ctx));
    if (typeof out === 'string') return out;
  }
  return null;
}

const STANDALONE_IMAGE = /^!\[([^\]]*)\]\(\s*(\S+?)(?:\s+"([^"]*)")?\s*\)$/;

function renderParagraph(node, ctx) {
  const attrs = anchorAttrs(node);
  const text = String(node.text ?? '');
  if (ctx && typeof ctx.renderStandaloneImage === 'function') {
    const m = STANDALONE_IMAGE.exec(text.trim());
    if (m) {
      const figure = ctx.renderStandaloneImage(
        { alt: m[1], ref: m[2], title: m[3] ?? null },
        node,
        ctx,
      );
      if (typeof figure === 'string') return figure;
    }
  }
  return `<p${attrs}>${glyph(node)}${inlineOf(ctx)(text, ctx)}</p>`;
}

function renderBlock(node, ctx) {
  if (!node || typeof node.type !== 'string') return '<!-- unrendered: unknown -->';
  switch (node.type) {
    case 'heading': {
      const depth = Math.min(6, Math.max(1, node.depth || 1));
      return `<h${depth}${anchorAttrs(node)}>${glyph(node)}${inlineOf(ctx)(String(node.text ?? ''), ctx)}</h${depth}>`;
    }
    case 'paragraph':
      return renderParagraph(node, ctx);
    case 'code': {
      const cls = node.lang ? ` class="language-${escapeAttr(node.lang)}"` : '';
      return `<pre${anchorAttrs(node)}>${glyph(node)}<code${cls}>${escapeHtml(node.text)}</code></pre>`;
    }
    case 'blockquote':
      return `<blockquote${anchorAttrs(node)}>${glyph(node)}${renderBlocks(node.children || [], ctx)}</blockquote>`;
    case 'thematicBreak':
      return `<hr${anchorAttrs(node)}>`;
    case 'frontMatter':
      return `<section class="front-matter"${anchorAttrs(node)}>${glyph(node)}<em class="fm-name">Front matter</em><pre>${escapeHtml(node.raw)}</pre></section>`;
    case 'list':
    case 'table': {
      const out = renderViaPlugin(node, ctx);
      return out ?? `<!-- unrendered: ${node.type} -->`;
    }
    default: {
      const out = renderViaPlugin(node, ctx);
      return out ?? `<!-- unrendered: ${node.type} -->`;
    }
  }
}

export function renderBlocks(children, ctx = {}) {
  return (children || []).map((node) => renderBlock(node, ctx)).join('\n');
}

export function renderDocument(doc, ctx = {}) {
  const children = Array.isArray(doc) ? doc : (doc && doc.children) || [];
  return renderBlocks(children, ctx);
}

export default renderDocument;
