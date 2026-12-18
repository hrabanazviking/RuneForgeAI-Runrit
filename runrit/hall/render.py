"""WS-3 FRONT slice — the Hall page, server-rendered (DESIGN §5.2).

``hall_page(vm)`` is a pure function: a view-model dict in, a complete
HTML document out. No I/O, no globals mutated, no JavaScript, no
external assets. Every piece of user text is escaped with
``html.escape`` — file names, shelf names, holder names, previews,
snippets, the search query and the flash line are all user data.

The view-model shape is fixed (the WEB slice builds to it)::

    {
        "account": Account,
        "place": str,                      # a Place value, e.g. "hall"
        "shelf_id": str | None,
        "shelves": [Shelf],
        "counts": {place_value: int},
        "files": [FileView],
        "usage": StoreUsage,
        "sort": str,                       # a Sort value
        "view": str,                       # "cards" | "rows"
        "query": str,
        "flash": str | None,
        "store_down": bool,
    }

where ``FileView`` is::

    {"rec": FileRec, "starred": bool, "eye": bool,
     "holders": [{"name", "kind"}],
     "grantor": {"name", "kind"} | None,
     "preview": str, "snippet": str | None}
"""

from __future__ import annotations

import html
import time
import urllib.parse
from datetime import datetime, timezone

from .contracts import TRASH_RETENTION_DAYS, AccountKind, FileKind, Place

# ---------------------------------------------------------------------------
# Small access / normalisation helpers (vm values may arrive as the
# contracts enums or as their plain string values — accept both).
# ---------------------------------------------------------------------------


def _get(obj, key, default=None):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _value(v, default=""):
    """Enum -> its value; anything else -> str()."""
    if v is None:
        return default
    val = getattr(v, "value", None)
    if isinstance(val, str):
        return val
    return str(v)


def _esc(v) -> str:
    return html.escape("" if v is None else str(v), quote=True)


def _q(v) -> str:
    return urllib.parse.quote("" if v is None else str(v), safe="")


SIGIL = (
    '<svg class="sigil" viewBox="0 0 40 40" aria-hidden="true">'
    '<rect x="4" y="4" width="32" height="32" rx="4" fill="none" '
    'stroke="#c9c4d4" stroke-width="2"/>'
    '<path d="M4 14h32M4 26h32M14 4v32M26 4v32" stroke="#c9c4d4" '
    'stroke-width="1.4"/>'
    '<circle cx="20" cy="20" r="4.5" fill="#5b2ea6" stroke="#c9c4d4" '
    'stroke-width="1.4"/></svg>'
)

PLACES = [
    (Place.HALL.value, "Hall", "⌂"),
    (Place.MINE.value, "Mine", "✎"),
    (Place.SHARED.value, "Shared with me", "⤨"),
    (Place.STARRED.value, "Starred", "ᚦ"),
    (Place.MEDIA.value, "Media", "▣"),
    (Place.TRASH.value, "Trash", "♲"),
]
PLACE_LABELS = {value: label for value, label, _ in PLACES}

KIND_LABELS = {
    FileKind.IMAGE.value: "Picture",
    FileKind.AUDIO.value: "Audio",
    FileKind.VIDEO.value: "Video",
    FileKind.MARKDOWN.value: "Markdown",
    FileKind.OTHER.value: "File",
}

SORTS = [
    ("last_carved", "Last carved"),
    ("name", "Name"),
    ("size", "Size"),
]


def human_bytes(n) -> str:
    """Humane size words: 512 B, 12.4 GB, 1.8 TB."""
    try:
        n = float(n)
    except (TypeError, ValueError):
        n = 0.0
    units = ["B", "KB", "MB", "GB", "TB", "PB"]
    i = 0
    while n >= 1024 and i < len(units) - 1:
        n /= 1024.0
        i += 1
    if i == 0:
        return f"{int(n)} B"
    return f"{n:.1f} {units[i]}"


_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def time_words(ts, now=None) -> str:
    """Last-carved time, in words (DESIGN §5.2: always words, never raw)."""
    if now is None:
        now = time.time()
    try:
        ts = float(ts)
    except (TypeError, ValueError):
        return "at an unknown time"
    diff = now - ts
    if diff < 60:
        return "just now"
    if diff < 3600:
        m = int(diff // 60)
        return f"{m} minute ago" if m == 1 else f"{m} minutes ago"
    if diff < 86400:
        h = int(diff // 3600)
        return f"{h} hour ago" if h == 1 else f"{h} hours ago"
    if diff < 2 * 86400:
        return "yesterday"
    if diff < 7 * 86400:
        d = int(diff // 86400)
        return f"{d} days ago"
    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    return f"{_MONTHS[dt.month - 1]} {dt.day}, {dt.year}"


def days_left(rec, now=None) -> int:
    if now is None:
        now = time.time()
    trashed_at = _get(rec, "trashed_at")
    if trashed_at is None:
        return TRASH_RETENTION_DAYS
    elapsed_days = int((now - float(trashed_at)) // 86400)
    return max(0, TRASH_RETENTION_DAYS - elapsed_days)


def _kindmark(kind) -> str:
    k = _value(kind)
    return f'<span class="kindmark {_esc(k)}">{_esc(k)}</span>'


def _place_url(place, shelf_id=None, sort=None, view=None, query=None):
    params = {}
    if place:
        params["place"] = place
    if shelf_id:
        params["shelf"] = shelf_id
    if sort:
        params["sort"] = sort
    if view:
        params["view"] = view
    if query:
        params["q"] = query
    if not params:
        return "/"
    return "/?" + urllib.parse.urlencode(params)


# ---------------------------------------------------------------------------
# Per-file pieces
# ---------------------------------------------------------------------------


def _owner_line(fv, account) -> str:
    rec = _get(fv, "rec")
    grantor = _get(fv, "grantor")
    if grantor is not None:
        return (
            f'Shared by {_kindmark(_get(grantor, "kind"))} '
            f'{_esc(_get(grantor, "name"))}'
        )
    acct_id = _get(account, "id")
    if acct_id is not None and _get(rec, "owner_id") == acct_id:
        kind = _value(_get(account, "kind"))
        return (
            f'{_kindmark(kind)} {_esc(_get(account, "name"))} · mine'
        )
    return f'Owner {_esc(_get(rec, "owner_id"))}'


def _holders_line(fv) -> str:
    holders = _get(fv, "holders") or []
    if not holders:
        return ""
    parts = []
    for h in holders:
        parts.append(f'{_kindmark(_get(h, "kind"))} {_esc(_get(h, "name"))}')
    return '<span class="holders">Shared with ' + ", ".join(parts) + "</span>"


def _eye_line(fv) -> str:
    if _get(fv, "eye"):
        return ('<span class="eye" title="Read-only for you">'
                '<span aria-hidden="true">👁</span> read-only for you</span>')
    return ""


def _star_form(fv) -> str:
    rec = _get(fv, "rec")
    fid = _esc(_get(rec, "id"))
    starred = bool(_get(fv, "starred"))
    action = "/act/unstar" if starred else "/act/star"
    label = "Starred" if starred else "Star this file"
    word = "Starred" if starred else "Star"
    cls = "star on" if starred else "star"
    return (
        f'<form class="starform" method="post" action="{action}">'
        f'<input type="hidden" name="file_id" value="{fid}">'
        f'<button class="{cls}" type="submit" aria-label="{label}">'
        f'<span aria-hidden="true">ᚦ</span> {word}</button></form>'
    )


def _menu(fv, shelves) -> str:
    """The ⋮ menu — exactly the nine doors of DESIGN §5.2."""
    rec = _get(fv, "rec")
    fid_raw = _get(rec, "id")
    fid = _esc(fid_raw)
    fid_url = _q(fid_raw)
    name = _esc(_get(rec, "name"))
    shelf_options = ['<option value="">Hall floor (no shelf)</option>']
    for s in shelves or []:
        sel = " selected" if _get(s, "id") == _get(rec, "shelf_id") else ""
        shelf_options.append(
            f'<option value="{_esc(_get(s, "id"))}"{sel}>'
            f'{_esc(_get(s, "name"))}</option>'
        )
    return (
        '<details class="menu">'
        f'<summary aria-label="More actions for {name}">'
        '<span aria-hidden="true">⋮</span> Menu</summary>'
        '<div class="menu-list">'
        f'<a href="/file/{fid_url}">Open</a>'
        f'<a href="/file/{fid_url}?view=fair">Open formatted</a>'
        f'<a href="/file/{fid_url}/share">Share…</a>'
        f'<a href="/file/{fid_url}/stones">Version stones…</a>'
        '<form method="post" action="/act/rename">'
        f'<input type="hidden" name="file_id" value="{fid}">'
        f'<label>Rename <input type="text" name="new_name" value="{name}"></label>'
        '<button type="submit">Rename</button></form>'
        '<form method="post" action="/act/move">'
        f'<input type="hidden" name="file_id" value="{fid}">'
        '<label>Move to shelf <select name="shelf_id">'
        + "".join(shelf_options) +
        '</select></label>'
        '<button type="submit">Move to shelf</button></form>'
        f'<a href="/file/{fid_url}/copy">Take a copy (.md)</a>'
        '<form method="post" action="/act/copy">'
        f'<input type="hidden" name="file_id" value="{fid}">'
        '<button type="submit">Make a copy</button></form>'
        '<form method="post" action="/act/trash">'
        f'<input type="hidden" name="file_id" value="{fid}">'
        '<button class="danger" type="submit">Move to Trash</button></form>'
        '</div></details>'
    )


def _preview_html(fv) -> str:
    rec = _get(fv, "rec")
    kind = _value(_get(rec, "kind"))
    if kind in (FileKind.IMAGE.value, FileKind.AUDIO.value,
                FileKind.VIDEO.value, FileKind.OTHER.value):
        # Media tile: kind + label in words. Never a fake image.
        label = KIND_LABELS.get(kind, "File")
        media_label = _get(rec, "media_label")
        detail = f" · {_esc(media_label)}" if media_label else ""
        glyph = {"image": "❖", "audio": "♪", "video": "▶"}.get(kind, "▣")
        return (
            '<div class="preview media"><div class="ph">'
            f'<span aria-hidden="true">{glyph}</span>'
            f'<span class="media-kind">{_esc(label)}{detail}</span>'
            '</div></div>'
        )
    preview = _get(fv, "preview") or ""
    paras = []
    for chunk in str(preview).split("\n"):
        chunk = chunk.strip()
        if chunk:
            paras.append(f"<p>{_esc(chunk)}</p>")
    if not paras:
        paras.append("<p></p>")
    return '<div class="preview">' + "".join(paras) + "</div>"


def _snippet_html(fv) -> str:
    snippet = _get(fv, "snippet")
    if snippet:
        return (f'<p class="snippet">Found in the words: '
                f'{_esc(snippet)}</p>')
    return ""


def _stone_words(rec) -> str:
    n = _get(rec, "stone_count") or 0
    return f"{n} stone" if n == 1 else f"{n} stones"


def _carved_words(rec) -> str:
    kind = _value(_get(rec, "kind"))
    verb = "Carved" if kind == FileKind.MARKDOWN.value else "Added"
    return f"{verb} {time_words(_get(rec, 'updated_at'))}"


def _trash_extras(fv, account) -> str:
    """Days-left words, the Restore door, and — for a human owner or
    warden only, never an agent — the twice-confirmed purge form."""
    rec = _get(fv, "rec")
    fid = _esc(_get(rec, "id"))
    left = days_left(rec)
    parts = [
        f'<p class="days-left">In Trash · kept {TRASH_RETENTION_DAYS} days '
        f'— {left} day left</p>' if left == 1 else
        f'<p class="days-left">In Trash · kept {TRASH_RETENTION_DAYS} days '
        f'— {left} days left</p>',
        '<form method="post" action="/act/restore">'
        f'<input type="hidden" name="file_id" value="{fid}">'
        '<button type="submit">Restore</button></form>',
    ]
    kind = _value(_get(account, "kind"))
    is_owner = _get(rec, "owner_id") == _get(account, "id")
    if kind != AccountKind.AGENT.value and (is_owner or _get(account, "is_warden")):
        parts.append(
            '<form class="purge" method="post" action="/act/purge">'
            f'<input type="hidden" name="file_id" value="{fid}">'
            '<p>Empty permanently — this cannot be undone.</p>'
            '<label><input type="checkbox" name="confirm_one" required> '
            'I understand this destroys the file permanently</label>'
            '<label><input type="checkbox" name="confirm_two" required> '
            'I confirm again — empty this file permanently</label>'
            '<button class="danger" type="submit">Empty permanently</button>'
            '</form>'
        )
    return "".join(parts)


def _checkbox(fv) -> str:
    rec = _get(fv, "rec")
    return (
        f'<input class="sel" type="checkbox" name="file_id" '
        f'value="{_esc(_get(rec, "id"))}" form="bulk-form" '
        f'aria-label="Select {_esc(_get(rec, "name"))}">'
    )


def _card(fv, account, shelves, place) -> str:
    rec = _get(fv, "rec")
    name = _esc(_get(rec, "name"))
    fid_url = _q(_get(rec, "id"))
    sub_bits = [_owner_line(fv, account), _carved_words(rec), _stone_words(rec)]
    holders = _holders_line(fv)
    if holders:
        sub_bits.append(holders)
    eye = _eye_line(fv)
    if eye:
        sub_bits.append(eye)
    if place == Place.TRASH.value:
        actions = _trash_extras(fv, account)
        checkbox = ""
    else:
        actions = _star_form(fv) + _menu(fv, shelves)
        checkbox = _checkbox(fv)
    return (
        '<article class="card">'
        + _preview_html(fv)
        + '<div class="meta"><div class="meta-main">'
        + checkbox
        + f'<div class="nm"><a href="/file/{fid_url}">{name}</a></div>'
        + f'<div class="sub">{" · ".join(sub_bits)}</div>'
        + _snippet_html(fv)
        + '</div>'
        + actions
        + '</div></article>'
    )


def _row(fv, account, shelves, place) -> str:
    rec = _get(fv, "rec")
    name = _esc(_get(rec, "name"))
    fid_url = _q(_get(rec, "id"))
    kind = _value(_get(rec, "kind"))
    if kind == FileKind.MARKDOWN.value:
        preview_text = _esc(_get(fv, "preview") or "")
    else:
        label = KIND_LABELS.get(kind, "File")
        media_label = _get(rec, "media_label")
        preview_text = _esc(label + (f" · {media_label}" if media_label else ""))
    snippet = _get(fv, "snippet")
    if snippet:
        preview_text += f' — {_esc(snippet)}'
    holders = _holders_line(fv) or "—"
    eye = _eye_line(fv)
    if place == Place.TRASH.value:
        actions = _trash_extras(fv, account)
        checkbox = ""
    else:
        actions = _star_form(fv) + _menu(fv, shelves)
        checkbox = _checkbox(fv)
    return (
        '<tr>'
        f'<td>{checkbox}</td>'
        f'<td class="nm"><a href="/file/{fid_url}">{name}</a></td>'
        f'<td class="preview-cell">{preview_text}</td>'
        f'<td>{_owner_line(fv, account)}{(" " + eye) if eye else ""}</td>'
        f'<td>{holders}</td>'
        f'<td>{_esc(human_bytes(_get(rec, "size")))}</td>'
        f'<td>{_esc(_carved_words(rec))}</td>'
        f'<td>{_esc(_stone_words(rec))}</td>'
        f'<td class="row-actions">{actions}</td>'
        '</tr>'
    )


# ---------------------------------------------------------------------------
# Chrome: top bar, rail, floor head, empty states
# ---------------------------------------------------------------------------


def _topbar(vm, account, query) -> str:
    name = _get(account, "name") or ""
    initial = _esc(str(name)[:1].upper() or "?")
    kind = _value(_get(account, "kind"))
    return (
        '<header class="topbar"><div class="brand">'
        + SIGIL
        + '<div><div class="hall-name">RÚNRIT</div>'
        '<div class="hall-sub">the house Markdown hall</div></div></div>'
        '<form class="search" method="get" action="/" role="search">'
        '<span aria-hidden="true">⌕</span>'
        f'<input type="search" name="q" value="{_esc(query)}" '
        'placeholder="Search names and the words inside files…" '
        'aria-label="Search names and the words inside files">'
        '<button type="submit">Search</button></form>'
        f'<div class="avatar" title="{_esc(name)} — my account">{initial}</div>'
        f'<div class="account-kind">{_kindmark(kind)} {_esc(name)}</div>'
        '</header>'
    )


def _rail(vm, account, place, shelf_id, counts, shelves, usage) -> str:
    parts = ['<nav class="rail" aria-label="Places">']
    # The ᚱ New pill + its menu doors.
    parts.append(
        '<details class="newmenu"><summary class="newbtn">'
        '<span aria-hidden="true">ᚱ</span><span class="lbl">New</span></summary>'
        '<div class="newmenu-list">'
        '<a href="/act/new">New Markdown file</a>'
        '<a href="/act/new-shelf">New shelf</a>'
        '<a href="/act/upload">Upload a file</a>'
        '<a href="/act/upload-media">Upload media</a>'
        '</div></details>'
    )
    for value, label, glyph in PLACES:
        active = ' class="place active"' if value == place and not shelf_id else ' class="place"'
        count = counts.get(value)
        count_html = (f'<span class="count">{_esc(count)}</span>'
                      if count is not None else "")
        parts.append(
            f'<a{active} href="{_esc(_place_url(value))}">'
            f'<span class="glyph" aria-hidden="true">{glyph}</span>'
            f'<span class="lbl">{_esc(label)}</span>{count_html}</a>'
        )
    if shelves:
        parts.append("<h4>Shelves</h4>")
        for s in shelves:
            active = (' class="place shelf-link active"'
                      if shelf_id == _get(s, "id") else ' class="place shelf-link"')
            parts.append(
                f'<a{active} href="{_esc(_place_url(place, shelf_id=_get(s, "id")))}">'
                '<span class="glyph" aria-hidden="true">▤</span>'
                f'<span class="lbl">{_esc(_get(s, "name"))}</span></a>'
            )
    kind = _value(_get(account, "kind"))
    if _get(account, "is_warden") or kind == AccountKind.AGENT.value:
        parts.append("<h4>Keeping</h4>")
        parts.append(
            '<a class="place agent-link" href="/agents">'
            '<span class="glyph" aria-hidden="true">⚿</span>'
            '<span class="lbl">Agent seats</span></a>'
        )
    used = _get(usage, "used_bytes")
    total = _get(usage, "total_bytes")
    pct = 0.0
    if total:
        pct = min(100.0, 100.0 * float(used or 0) / float(total))
    parts.append(
        '<div class="meter" aria-label="Store usage">'
        f'<div class="bar"><i style="width:{pct:.1f}%"></i></div>'
        f'<p><b>{_esc(human_bytes(used))}</b> of '
        f'{_esc(human_bytes(total))} on the Pi\'s drive</p></div>'
    )
    parts.append("</nav>")
    return "".join(parts)


def _floor_head(vm, place, shelf_id, shelves, sort, view, query) -> str:
    shelf = None
    for s in shelves or []:
        if _get(s, "id") == shelf_id:
            shelf = s
            break
    crumbs = [f'<a href="{_esc(_place_url(place))}">{_esc(PLACE_LABELS.get(place, place))}</a>']
    if shelf is not None:
        crumbs.append(
            f'<a href="{_esc(_place_url(place, shelf_id=shelf_id))}">'
            f'{_esc(_get(shelf, "name"))}</a>'
        )
    if query:
        crumbs.append(f'<span>Search: {_esc(query)}</span>')
    hidden = []
    if place:
        hidden.append(f'<input type="hidden" name="place" value="{_esc(place)}">')
    if shelf_id:
        hidden.append(f'<input type="hidden" name="shelf" value="{_esc(shelf_id)}">')
    if query:
        hidden.append(f'<input type="hidden" name="q" value="{_esc(query)}">')
    if view:
        hidden.append(f'<input type="hidden" name="view" value="{_esc(view)}">')
    options = []
    for value, label in SORTS:
        sel = " selected" if sort == value else ""
        options.append(f'<option value="{value}"{sel}>{label}</option>')
    cards_url = _place_url(place, shelf_id, sort, "cards", query)
    rows_url = _place_url(place, shelf_id, sort, "rows", query)
    cards_pressed = "true" if view != "rows" else "false"
    rows_pressed = "true" if view == "rows" else "false"
    return (
        '<div class="floor-head"><div class="crumbs">'
        + ' <span aria-hidden="true">›</span> '.join(crumbs)
        + '</div><div class="spacer"></div>'
        '<form class="sortform" method="get" action="/">'
        + "".join(hidden)
        + '<label>Sort: <select name="sort">'
        + "".join(options)
        + '</select></label><button type="submit">Sort</button></form>'
        '<div role="group" aria-label="Floor view">'
        f'<a class="viewbtn" aria-pressed="{cards_pressed}" '
        f'href="{_esc(cards_url)}">▦ Cards</a>'
        f'<a class="viewbtn" aria-pressed="{rows_pressed}" '
        f'href="{_esc(rows_url)}">☰ Rows</a>'
        '</div></div>'
    )


def _empty_state(place, shelf_id, shelves, query) -> str:
    mark = f'<div class="empty-mark">{SIGIL}</div>'
    new_door = '<a class="door" href="/act/new">New Markdown file</a>'
    upload_door = '<a class="door" href="/act/upload">Upload a file</a>'
    if query:
        return (
            '<section class="empty">' + mark
            + f'<p>No files match &ldquo;{_esc(query)}&rdquo;.</p>'
            '<p class="empty-doors">'
            '<a class="door" href="/">Clear the search</a>'
            f'<a class="door" href="/act/new?name={_q(query)}">'
            'New file with this name</a></p></section>'
        )
    if place == Place.TRASH.value:
        return (
            '<section class="empty">' + mark
            + '<p>Trash is empty. Files moved here are kept 30 days, '
            'and can be restored at any time in those 30 days, before '
            'they can be emptied for good.</p>'
            '<p class="empty-doors">'
            '<a class="door" href="/?place=hall">Back to the Hall</a>'
            '</p></section>'
        )
    if shelf_id:
        shelf_name = ""
        for s in shelves or []:
            if _get(s, "id") == shelf_id:
                shelf_name = _get(s, "name") or ""
        return (
            '<section class="empty">' + mark
            + f'<p>This shelf — {_esc(shelf_name)} — is empty. '
            'Put a first file on it.</p>'
            f'<p class="empty-doors">{new_door}{upload_door}</p></section>'
        )
    if place == Place.HALL.value:
        return (
            '<section class="empty">' + mark
            + '<p>The hall is empty. Every saga starts with a single file.</p>'
            f'<p class="empty-doors">{new_door}'
            '<a class="door" href="/act/upload">Upload</a></p></section>'
        )
    label = PLACE_LABELS.get(place, place)
    return (
        '<section class="empty">' + mark
        + f'<p>Nothing is in {_esc(label)} yet.</p>'
        f'<p class="empty-doors">{new_door}{upload_door}</p></section>'
    )


def _bulk_bar(shelves) -> str:
    shelf_options = ['<option value="">Hall floor (no shelf)</option>']
    for s in shelves or []:
        shelf_options.append(
            f'<option value="{_esc(_get(s, "id"))}">'
            f'{_esc(_get(s, "name"))}</option>'
        )
    return (
        '<form class="bulkbar" id="bulk-form" method="post" action="/act/bulk">'
        '<span class="bulk-label">Selected files:</span>'
        '<label>Move to shelf <select name="shelf_id">'
        + "".join(shelf_options) + '</select></label>'
        '<button type="submit" formaction="/act/move">Move to shelf</button>'
        '<button type="submit" formaction="/act/share">Share</button>'
        '<a class="bulk-link" href="/bulk/copies">Take copies</a>'
        '<button class="danger" type="submit" formaction="/act/trash">'
        'Move to Trash</button></form>'
    )


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------


def hall_page(vm) -> str:
    account = _get(vm, "account")
    place = _value(_get(vm, "place"), Place.HALL.value) or Place.HALL.value
    shelf_id = _get(vm, "shelf_id")
    shelves = _get(vm, "shelves") or []
    raw_counts = _get(vm, "counts") or {}
    counts = {_value(k): v for k, v in dict(raw_counts).items()}
    files = _get(vm, "files") or []
    usage = _get(vm, "usage")
    sort = _value(_get(vm, "sort"), "last_carved") or "last_carved"
    view = _value(_get(vm, "view"), "cards") or "cards"
    query = _get(vm, "query") or ""
    flash = _get(vm, "flash")
    store_down = bool(_get(vm, "store_down"))

    out = [
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Rúnrit — The Hall</title>'
        '<link rel="stylesheet" href="/static/hall.css"></head><body>',
        _topbar(vm, account, query),
        '<div class="frame">',
        _rail(vm, account, place, shelf_id, counts, shelves, usage),
        '<main class="floor">',
        _floor_head(vm, place, shelf_id, shelves, sort, view, query),
    ]
    if flash:
        out.append(f'<p class="flash" role="status">{_esc(flash)}</p>')
    if store_down:
        out.append(
            '<section class="store-down"><div class="empty-mark">'
            + SIGIL
            + '</div><p>The Store cannot be reached.</p>'
            '<p class="empty-doors"><a class="door" href="/">Try again</a></p>'
            '</section>'
        )
    if not files:
        if not store_down:
            out.append(_empty_state(place, shelf_id, shelves, query))
        else:
            out.append(
                '<section class="empty last-seen"><p>Last seen — '
                'no files were in the last-seen hall.</p></section>'
            )
    else:
        body = []
        if place != Place.TRASH.value:
            body.append(_bulk_bar(shelves))
        if view == "rows":
            rows = "".join(_row(fv, account, shelves, place) for fv in files)
            body.append(
                '<table class="rows"><thead><tr>'
                '<th>Select</th><th>Name</th><th>Preview</th><th>Owner</th>'
                '<th>Shared with</th><th>Size</th><th>Last carved</th>'
                '<th>Stones</th><th>Actions</th></tr></thead>'
                f'<tbody>{rows}</tbody></table>'
            )
        else:
            cards = "".join(_card(fv, account, shelves, place) for fv in files)
            body.append(f'<section class="grid" aria-label="Files">{cards}</section>')
        inner = "".join(body)
        if store_down:
            out.append(
                '<div class="last-seen"><p class="last-seen-label">'
                'Last seen</p>' + inner + '</div>'
            )
        else:
            out.append(inner)
    out.append('</main></div></body></html>')
    return "".join(out)
