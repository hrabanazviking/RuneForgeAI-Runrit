// stones-panel.js — final-integration wiring: the Stone Row panel
// (WS-8) inside the Raw Bench frame (WS-4), over the HTTP store.
//
// The frame's Stones door was a registered-handler seam; this module
// registers the real panel: RunritPanel over RunritHttpStore, so the
// Row the editor shows is the server's Stone Row — list, compare,
// restore (through WS-8's honest pre-dialog), and naming (Steward's
// door; the server refuses other hands in plain words).
const F = window.__runritFrame;
if (F && F.fileId && window.RunritPanel && window.RunritHttpStore) {
  const store = window.RunritHttpStore.createHttpStore({});
  const root = document.getElementById('panel-root');
  let panel = null;
  function ensurePanel() {
    if (panel) return panel;
    panel = window.RunritPanel.createPanel(root, store, F.fileId, {
      role: 'steward',
      onRestore: (stone) => {
        if (window.RunritRestore) {
          window.RunritRestore.openRestoreDialog({
            store, fileId: F.fileId, stone,
            onDone: () => { panel.refresh(); window.location.reload(); },
          });
        }
      },
      onName: (stone) => {
        if (window.RunritNaming) {
          window.RunritNaming.openNameEditor({
            stone, role: 'steward',
            onCommit: async (name) => {
              const r = await store.nameStone(F.fileId, stone.id, name);
              if (r && r.error) throw new Error(r.error);
              panel.refresh();
            },
          });
        }
      },
      onCompare: async (a, b) => {
        const [ra, rb] = await Promise.all([
          store.readStone(F.fileId, a), store.readStone(F.fileId, b)]);
        const pre = document.getElementById('stones-compare');
        if (pre) {
          pre.hidden = false;
          pre.textContent =
            '--- stone ' + a + ' ---\n' + (ra.content ?? ra.error) +
            '\n--- stone ' + b + ' ---\n' + (rb.content ?? rb.error);
        }
      },
    });
    return panel;
  }
  F.registerPanelHandler('stones', () => { ensurePanel().open(); });
}
