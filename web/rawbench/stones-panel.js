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

// --- The Share door (WS-7's grants, DESIGN 7.1) ----------------------
// A plain form over the share endpoints: name a holder (person or
// agent seat), choose the role with its gloss, Grant; the holders
// list names everyone with their kind and role, each with Revoke.
if (F && F.fileId) {
  let sharePanel = null;
  function esc(s) { return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }
  async function refreshShare() {
    const res = await fetch('/file/' + encodeURIComponent(F.fileId) + '/share');
    const list = document.getElementById('share-holders');
    if (!res.ok) { list.textContent = 'The holders could not be listed.'; return; }
    const data = await res.json();
    list.innerHTML = data.holders.map((h) =>
      '<li>' + esc(h.holder) + ' \u00b7 ' + esc(h.kind) + ' \u00b7 ' + esc(h.role) +
      (h.role !== 'owner' ? ' <button type="button" data-revoke="' + esc(h.holder) + '">Revoke</button>' : '') +
      '</li>').join('');
    list.querySelectorAll('[data-revoke]').forEach((b) => b.addEventListener('click', async () => {
      await fetch('/file/' + encodeURIComponent(F.fileId) + '/share/revoke', {
        method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ holder: b.getAttribute('data-revoke') }),
      });
      refreshShare();
    }));
  }
  F.registerPanelHandler('share', () => {
    if (!sharePanel) {
      sharePanel = document.createElement('section');
      sharePanel.className = 'share-panel';
      sharePanel.innerHTML =
        '<h2>Share this file</h2>' +
        '<label>Hall-name or agent name <input id="share-holder" type="text"></label>' +
        '<label>Role <select id="share-role">' +
        '<option value="reader">Reader \u2014 may read and take copies</option>' +
        '<option value="rune-keeper">Rune-keeper \u2014 may read and carve</option>' +
        '<option value="steward">Steward \u2014 may read, carve, share onward, restore</option>' +
        '</select></label>' +
        '<button type="button" id="share-grant">Grant</button>' +
        '<p id="share-note" role="status"></p>' +
        '<h3>Who holds this file</h3><ul id="share-holders"></ul>' +
        '<button type="button" id="share-close">Close</button>';
      document.body.appendChild(sharePanel);
      sharePanel.querySelector('#share-close').addEventListener('click', () => { sharePanel.hidden = true; });
      sharePanel.querySelector('#share-grant').addEventListener('click', async () => {
        const note = sharePanel.querySelector('#share-note');
        const res = await fetch('/file/' + encodeURIComponent(F.fileId) + '/share', {
          method: 'POST', headers: { 'content-type': 'application/json' },
          body: JSON.stringify({
            holder: sharePanel.querySelector('#share-holder').value,
            role: sharePanel.querySelector('#share-role').value,
          }),
        });
        const data = await res.json().catch(() => ({}));
        note.textContent = res.ok ? (data.message || 'Granted.') : (data.error || 'The grant was refused.');
        if (res.ok) refreshShare();
      });
    }
    sharePanel.hidden = false;
    refreshShare();
  });
}
