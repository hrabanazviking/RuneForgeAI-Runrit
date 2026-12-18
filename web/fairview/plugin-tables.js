// plugin-tables.js — GFM pipe tables for the Rúnrit fair view (WS-5, W3).
// Vanilla ES module, zero dependencies. Imports nothing from parse.js:
// the consumer registers this plugin object with the parser.
// DESIGN §6.6: tables ruled in silver with a violet header row (styling is CSS; this module emits semantic HTML only).

function splitCells(line) {
  const cells = [];
  let cur = '';
  for (let k = 0; k < line.length; k++) {
    const ch = line[k];
    if (ch === '\\' && k + 1 < line.length && line[k + 1] === '|') {
      cur += '\\|';
      k++;
    } else if (ch === '|') {
      cells.push(cur);
      cur = '';
    } else {
      cur += ch;
    }
  }
  cells.push(cur);
  const trimmed = line.trim();
  if (trimmed.startsWith('|') && cells.length > 0 && cells[0].trim() === '') cells.shift();
  // Trailing pipe is an outer pipe only when not escaped.
  if (trimmed.endsWith('|') && !trimmed.endsWith('\\|') && cells.length > 0 && cells[cells.length - 1].trim() === '') cells.pop();
  return cells.map((c) => c.trim());
}

function parseDelimiter(line) {
  const cells = splitCells(line);
  if (cells.length === 0) return null;
  const align = [];
  for (const cell of cells) {
    if (!/^:?-+:?$/.test(cell)) return null;
    const left = cell.startsWith(':');
    const right = cell.endsWith(':');
    if (left && right) align.push('center');
    else if (right) align.push('right');
    else if (left) align.push('left');
    else align.push(null);
  }
  return align;
}

function normaliseRow(cells, width) {
  const out = cells.slice(0, width);
  while (out.length < width) out.push('');
  return out;
}

export function tryParse(lines, i, ctx) {
  if (!Array.isArray(lines) || i < 0 || i + 1 >= lines.length) return null;
  const headerLine = lines[i];
  if (typeof headerLine !== 'string' || !headerLine.includes('|')) return null;
  if (headerLine.trim() === '') return null;
  const align = parseDelimiter(lines[i + 1]);
  if (align === null) return null;
  const header = splitCells(headerLine);
  if (header.length !== align.length) return null;
  const width = header.length;
  const rows = [];
  let j = i + 2;
  while (j < lines.length && typeof lines[j] === 'string' && lines[j].trim() !== '' && lines[j].includes('|')) {
    rows.push(normaliseRow(splitCells(lines[j]), width));
    j++;
  }
  const node = {
    type: 'table',
    srcLine: i + 1,
    srcEnd: i + 2 + rows.length,
    align,
    header,
    rows,
  };
  return { node, next: j };
}

function alignStyle(a) {
  return a ? ` style="text-align:${a}"` : '';
}

export function render(node, ctx, api) {
  if (!node || node.type !== 'table') return null;
  const glyph = api && typeof api.glyph === 'function' ? api.glyph(node) : '';
  const inline = api && typeof api.renderInline === 'function'
    ? (t) => api.renderInline(t, ctx)
    : (t) => t;
  const headCells = node.header.map((cell, k) => `<th scope="col"${alignStyle(node.align[k])}>${inline(cell)}</th>`).join('');
  const bodyRows = node.rows.map((row) => {
    const tds = row.map((cell, k) => `<td${alignStyle(node.align[k])}>${inline(cell)}</td>`).join('');
    return `<tr>${tds}</tr>`;
  }).join('');
  return `<table data-src-line="${node.srcLine}" data-src-end="${node.srcEnd}"><caption class="src-caption">${glyph}</caption><thead><tr>${headCells}</tr></thead><tbody>${bodyRows}</tbody></table>`;
}

export const tablesPlugin = { name: 'tables', tryParse, render };
export const plugin = tablesPlugin;
export default tablesPlugin;
