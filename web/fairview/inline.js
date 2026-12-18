// STUB for WS-5 W5 tests — W4's real inline.js replaces this at integration.
// Trivially correct escaping renderInline only; no inline formatting.
export function renderInline(text) {
  return String(text ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}
export default renderInline;
