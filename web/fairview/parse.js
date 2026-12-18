// STUB for WS-5 W5 tests — the real parse.js (WS-5 sibling crew) replaces
// this at integration. Only the block-plugin registry surface render.js
// imports is provided, plus a parseDocument that refuses to pretend.
const registry = [];
export function registerBlockPlugin(plugin) { registry.push(plugin); return plugin; }
export function getBlockPlugins() { return [...registry]; }
export function __resetBlockPlugins() { registry.length = 0; }
export function parseDocument() { throw new Error('parse.js stub: parseDocument is not implemented in the W5 test stub'); }
