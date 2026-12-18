// plugins.js — WS-5 integration: the fair view's built-in block plugins.
//
// Registers the lists and tables plugins with the parser's registry, each
// stamped with the nodeType the renderer dispatches on (coordinator's pin:
// render dispatch is by nodeType first, then name — the plugins' own names
// are 'lists'/'tables', their node types 'list'/'table'). Consumers call
// registerBuiltinPlugins() once, before parsing or rendering.
import { registerBlockPlugin } from './parse.js';
import { listsPlugin } from './plugin-lists.js';
import { tablesPlugin } from './plugin-tables.js';

let registered = false;

export function registerBuiltinPlugins() {
  if (registered) return;
  registered = true;
  registerBlockPlugin({ ...listsPlugin, nodeType: 'list' });
  registerBlockPlugin({ ...tablesPlugin, nodeType: 'table' });
}

// createRenderContext(ctx) — the correctly-wired render context for hosts.
// render.js delegates standalone images as ctx.renderStandaloneImage(img,
// node, ctx), while media.js's functions take (img, ctx); this factory
// adapts the two, and stamps media.js's figure with the paragraph node's
// anchoring (data-src-line/data-src-end + its ᚱ glyph), so a figure in the
// fair view is a block like any other (coordinator's integration pin).
import { renderImage, renderStandaloneImage } from './media.js';
import { glyph, anchorAttrs } from './render.js';

export function createRenderContext(ctx = {}) {
  return {
    ...ctx,
    renderImage: (img) => renderImage(img, ctx),
    renderStandaloneImage: (img, node) => {
      const figure = renderStandaloneImage(img, ctx);
      if (typeof figure !== 'string' || !figure.startsWith('<figure') || !node) return figure;
      const open = figure.indexOf('>');
      return '<figure' + anchorAttrs(node) + figure.slice('<figure'.length, open + 1) + glyph(node) + figure.slice(open + 1);
    },
  };
}
