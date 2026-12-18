"""File / carve endpoints for the unified Rúnrit server (INT-CORE).

One process serves the door + account routes (WS-1), these editor file
endpoints (over the WS-2 Store / Stone Row), and the static web/ assets.

Auth: every handler here requires a valid session — build_server has
already resolved the session cookie into ctx.account; without one the
answer is a redirect to /login (the only unauthenticated paths are the
door's own /login and /first-entry routes). Stdlib only.
"""
from __future__ import annotations

import json
import pathlib

from runrit.web import Response, html, redirect
from runrit.errors import FileNotInStore, RunritError, StoneNotFound
from runrit.store import Carver
from runrit.carve import carve_with_precondition

WEB_ROOT = pathlib.Path(__file__).resolve().parent.parent / "web"

_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json",
    ".png": "image/png",
    ".svg": "image/svg+xml",
}


def _json(status, payload):
    return Response(status, json.dumps(payload),
                    {"Content-Type": "application/json"})


def _require_account(ctx):
    if ctx.account is None:
        return redirect("/login")
    return None


def _carver(ctx) -> Carver:
    kind = "agent" if getattr(ctx.account, "kind", "") == "agent" else "human"
    return Carver(name=ctx.account.hall_name, kind=kind)


def _get_record(ctx):
    return ctx.store.get(ctx.path_params["id"])


def get_editor(ctx):
    """GET /file/<id> — the raw-bench editor page for this file."""
    if (r := _require_account(ctx)) is not None:
        return r
    try:
        _get_record(ctx)
    except FileNotInStore:
        return _json(404, {"error": "no such file"})
    editor = WEB_ROOT / "rawbench" / "editor.html"
    if not editor.is_file():
        return _json(404, {"error": "editor page is not seated"})
    return html(editor.read_text(encoding="utf-8"))


def get_raw(ctx):
    """GET /file/<id>/raw — the file's true bytes, as text/plain."""
    if (r := _require_account(ctx)) is not None:
        return r
    try:
        data = ctx.store.read(ctx.path_params["id"])
    except FileNotInStore:
        return _json(404, {"error": "no such file"})
    return Response(200, data, {"Content-Type": "text/plain; charset=utf-8"})


def post_carve(ctx):
    """POST /file/<id>/carve {content, base_stone?} — carve through WS-2.

    With base_stone, the §10.4 precondition applies (a stale base is
    refused, never silently applied). Without one, the write goes
    through Store.write and a stone is cut in the same breath.
    Returns JSON {stone, state}.
    """
    if (r := _require_account(ctx)) is not None:
        return r
    file_id = ctx.path_params["id"]
    try:
        payload = json.loads(ctx.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return _json(400, {"error": "carve body must be JSON"})
    content = payload.get("content")
    if not isinstance(content, str):
        return _json(400, {"error": "carve body needs a string 'content'"})
    data = content.encode("utf-8")
    carver = _carver(ctx)
    try:
        if payload.get("base_stone"):
            stone = carve_with_precondition(
                ctx.store, ctx.stones, file_id, data, carver,
                base_stone_id=str(payload["base_stone"]))
        else:
            ctx.store.write(file_id, data)
            stone = ctx.stones.cut(file_id, data, carver, fold=False)
    except FileNotInStore:
        return _json(404, {"error": "no such file"})
    except RunritError as exc:
        return _json(409, {"error": str(exc),
                           "current_stone": getattr(exc, "current_stone_id", "")})
    return _json(200, {"stone": stone.stone_id, "state": "settled"})


def get_stones(ctx):
    """GET /file/<id>/stones — JSON list of the file's stones."""
    if (r := _require_account(ctx)) is not None:
        return r
    try:
        _get_record(ctx)
    except FileNotInStore:
        return _json(404, {"error": "no such file"})
    # WS-2 lists oldest-first; the endpoint contract (and the Stone
    # Row) speaks newest-first, as the JS stores were built against.
    stones = list(reversed(ctx.stones.list_stones(ctx.path_params["id"])))
    return _json(200, [{"id": s.stone_id,
                        "stone_id": s.stone_id,
                        "carver": s.carver.as_dict(),
                        "time": s.cut_at,
                        "carved_at": s.cut_at,
                        "note": s.note,
                        "name": s.name,
                        "words_added": s.words_added,
                        "words_removed": s.words_removed,
                        "content_hash": s.sha256} for s in stones])


def post_restore(ctx):
    """POST /file/<id>/restore {stone_id} — additive restore (§8.4):
    the Stone Row cuts its guard stones; the answer names the NEW stone."""
    if (r := _require_account(ctx)) is not None:
        return r
    file_id = ctx.path_params["id"]
    try:
        payload = json.loads(ctx.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return _json(400, {"error": "restore body must be JSON"})
    stone_id = payload.get("stone_id")
    if not stone_id:
        return _json(400, {"error": "restore body needs 'stone_id'"})
    try:
        stone = ctx.stones.restore(file_id, str(stone_id), _carver(ctx))
    except FileNotInStore:
        return _json(404, {"error": "no such file"})
    except StoneNotFound:
        return _json(404, {"error": "no such stone"})
    return _json(200, {"stone": stone.stone_id, "state": "settled"})


def get_stone_content(ctx):
    """GET /file/<id>/stones/<stone_id> — one stone's true bytes.

    The Stone Row's compare and the agent web both need a named
    stone's content, not only the living file's (WS-8 wiring wave).
    """
    if (r := _require_account(ctx)) is not None:
        return r
    try:
        _get_record(ctx)
        data = ctx.stones.read(ctx.path_params["id"],
                               ctx.path_params["sid"])
    except FileNotInStore:
        return _json(404, {"error": "no such file"})
    except StoneNotFound:
        return _json(404, {"error": "no such stone"})
    return Response(200, data, {"Content-Type": "text/plain; charset=utf-8"})


def post_stone_name(ctx):
    """POST /file/<id>/stones/<stone_id>/name {name} — name a stone.

    Naming is a Steward's door (DESIGN 8.4): the file's owner, or a
    hall-warden, may name. Anyone else is refused in plain words.
    """
    if (r := _require_account(ctx)) is not None:
        return r
    try:
        record = _get_record(ctx)
    except FileNotInStore:
        return _json(404, {"error": "no such file"})
    owner = getattr(record, "owner", "")
    if owner and owner != ctx.account.hall_name and not getattr(ctx.account, "is_warden", False):
        return _json(403, {"error": "only the file's owner or a warden may name its stones"})
    try:
        payload = json.loads(ctx.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return _json(400, {"error": "name body must be JSON"})
    name = payload.get("name")
    if not isinstance(name, str) or not name.strip():
        return _json(400, {"error": "name body needs a non-empty 'name'"})
    try:
        stone = ctx.stones.name_stone(ctx.path_params["id"],
                                       ctx.path_params["sid"], name.strip())
    except StoneNotFound:
        return _json(404, {"error": "no such stone"})
    return _json(200, {"stone": stone.stone_id, "name": stone.name})


def get_static(ctx):
    """GET /web/<path> — static assets from the repo's web/ tree."""
    if (r := _require_account(ctx)) is not None:
        return r
    rel = ctx.path_params["path"]
    target = (WEB_ROOT / rel).resolve()
    if WEB_ROOT.resolve() not in target.parents and target != WEB_ROOT.resolve():
        return _json(404, {"error": "not found"})
    if not target.is_file():
        return _json(404, {"error": "not found"})
    ctype = _CONTENT_TYPES.get(target.suffix.lower(),
                               "application/octet-stream")
    return Response(200, target.read_bytes(), {"Content-Type": ctype})


def routes():
    return [
        ("GET", "/file/{id}", get_editor),
        ("GET", "/file/{id}/raw", get_raw),
        ("POST", "/file/{id}/carve", post_carve),
        ("GET", "/file/{id}/stones", get_stones),
        ("GET", "/file/{id}/stones/{sid}", get_stone_content),
        ("POST", "/file/{id}/stones/{sid}/name", post_stone_name),
        ("POST", "/file/{id}/restore", post_restore),
        ("GET", "/web/{path:path}", get_static),
    ]
