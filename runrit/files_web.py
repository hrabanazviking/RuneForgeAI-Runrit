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


_READ_ROLES = ("owner", "reader", "rune-keeper", "steward")
_CARVE_ROLES = ("owner", "rune-keeper", "steward")
_STEWARD_ROLES = ("owner", "steward")


def _role_on(ctx, record):
    """The signed-in account's role on a file (DESIGN 7.2).

    'owner' for the owner or a warden; a grant role from the Hall's
    grant register; 'commons' for an ownerless file (the Hall treats
    unowned files as commons, WS-3); None when the account holds no
    passage at all. Until this wiring, every file endpoint answered
    any signed-in account — a hole the share gate closes.
    """
    owner = getattr(record, "owner", "") or ""
    if not owner:
        return "commons"
    if owner in (str(ctx.account.id), ctx.account.hall_name):
        return "owner"
    if getattr(ctx.account, "is_warden", False):
        return "owner"
    if ctx.hall_store is not None:
        for g in ctx.hall_store.grants_for(record.file_id):
            if g.account_id in (str(ctx.account.id), ctx.account.hall_name):
                return g.role.value
    return None


def _gate(ctx, roles):
    """Return (record, None) when the account passes, else (None, resp)."""
    try:
        record = _get_record(ctx)
    except FileNotInStore:
        return None, _json(404, {"error": "no such file"})
    role = _role_on(ctx, record)
    if role == "commons" or role in roles:
        return record, None
    return None, _json(403, {"error": "You hold no passage to this file "
                             "that allows this act — ask its owner for a grant."})


def _carver(ctx) -> Carver:
    kind = "agent" if getattr(ctx.account, "kind", "") == "agent" else "human"
    return Carver(name=ctx.account.hall_name, kind=kind)


def _get_record(ctx):
    return ctx.store.get(ctx.path_params["id"])


def get_editor(ctx):
    """GET /file/<id> — the raw-bench editor page for this file."""
    if (r := _require_account(ctx)) is not None:
        return r
    _rec, denied = _gate(ctx, _READ_ROLES)
    if denied is not None:
        return denied
    editor = WEB_ROOT / "rawbench" / "editor.html"
    if not editor.is_file():
        return _json(404, {"error": "editor page is not seated"})
    return html(editor.read_text(encoding="utf-8"))


def get_raw(ctx):
    """GET /file/<id>/raw — the file's true bytes, as text/plain."""
    if (r := _require_account(ctx)) is not None:
        return r
    _rec, denied = _gate(ctx, _READ_ROLES)
    if denied is not None:
        return denied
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
    _rec, denied = _gate(ctx, _CARVE_ROLES)
    if denied is not None:
        return denied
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
    _rec, denied = _gate(ctx, _READ_ROLES)
    if denied is not None:
        return denied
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
    _rec, denied = _gate(ctx, _STEWARD_ROLES)
    if denied is not None:
        return denied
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
    _rec, denied = _gate(ctx, _READ_ROLES)
    if denied is not None:
        return denied
    try:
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
    record, denied = _gate(ctx, _STEWARD_ROLES)
    if denied is not None:
        return denied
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


def _resolve_holder(ctx, holder):
    """A holder name -> (account_id, kind, display) or None.

    People resolve through the WS-1 register; agent seats through
    the WS-9 seat register — DESIGN 7.1: an agent seat appears in
    completion exactly like a person, with its kind-mark.
    """
    acct = ctx.accounts.get_by_name(holder) if ctx.accounts else None
    if acct is not None:
        return str(acct.id), getattr(acct, "kind", "person"), acct.hall_name
    if ctx.agent_seats is not None:
        for seat in ctx.agent_seats.list_seats():
            if seat.name == holder:
                return seat.seat_id, "agent", seat.name
    return None


def get_share(ctx):
    """GET /file/<id>/share — who holds this file (DESIGN 7.1)."""
    if (r := _require_account(ctx)) is not None:
        return r
    record, denied = _gate(ctx, _READ_ROLES)
    if denied is not None:
        return denied
    holders = [{"holder": getattr(record, "owner", ""), "kind": "person",
                "role": "owner"}]
    if ctx.hall_store is not None:
        for g in ctx.hall_store.grants_for(record.file_id):
            holders.append({"holder": g.account_id, "kind": "person",
                            "role": g.role.value})
    return _json(200, {"file": record.file_id, "holders": holders})


def post_share(ctx):
    """POST /file/<id>/share {holder, role} — grant a passage (7.1).

    Owner or Steward may grant. The grant lands in the Hall's grant
    register; for an agent seat it ALSO lands in the agent web's
    grant register, so the seat's own door honours it.
    """
    if (r := _require_account(ctx)) is not None:
        return r
    record, denied = _gate(ctx, _STEWARD_ROLES)
    if denied is not None:
        return denied
    try:
        payload = json.loads(ctx.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return _json(400, {"error": "share body must be JSON"})
    holder = payload.get("holder")
    role = payload.get("role")
    if not holder or role not in ("reader", "rune-keeper", "steward"):
        return _json(400, {"error": "share body needs 'holder' and a role "
                          "of reader / rune-keeper / steward"})
    resolved = _resolve_holder(ctx, str(holder))
    if resolved is None:
        return _json(404, {"error": "No holder by that name — check the "
                            "letters and try again."})
    holder_id, kind, display = resolved
    if ctx.hall_store is not None:
        from runrit.hall.contracts import Role
        ctx.hall_store.add_grant(record.file_id, holder_id, Role(role))
    if kind == "agent" and ctx.agent_store is not None:
        from datetime import datetime, timezone
        from runrit.agentweb.store import Grant as AgentGrant
        ctx.agent_store.add_grant(AgentGrant(
            file_id=record.file_id, holder_id=holder_id,
            holder_kind="agent", role=role,
            granted_by=str(ctx.account.id),
            granted_at=datetime.now(timezone.utc).isoformat()))
    return _json(200, {"granted": display, "kind": kind, "role": role,
                       "message": f"Granted — {display} may now hold "
                                  f"{role} passage to this file."})


def post_share_revoke(ctx):
    """POST /file/<id>/share/revoke {holder} — withdraw a grant."""
    if (r := _require_account(ctx)) is not None:
        return r
    record, denied = _gate(ctx, _STEWARD_ROLES)
    if denied is not None:
        return denied
    try:
        payload = json.loads(ctx.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return _json(400, {"error": "revoke body must be JSON"})
    holder = payload.get("holder")
    resolved = _resolve_holder(ctx, str(holder)) if holder else None
    if resolved is None:
        return _json(404, {"error": "No holder by that name."})
    holder_id, kind, display = resolved
    removed = False
    if ctx.hall_store is not None:
        removed = ctx.hall_store.remove_grant(record.file_id, holder_id)
    if kind == "agent" and ctx.agent_store is not None:
        removed = ctx.agent_store.remove_grant(record.file_id, holder_id) or removed
    return _json(200, {"revoked": display, "was_present": removed})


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
        ("GET", "/file/{id}/share", get_share),
        ("POST", "/file/{id}/share", post_share),
        ("POST", "/file/{id}/share/revoke", post_share_revoke),
        ("GET", "/web/{path:path}", get_static),
    ]
