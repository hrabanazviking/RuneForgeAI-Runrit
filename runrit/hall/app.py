"""WS-3 WEB slice — the Hall WSGI application (DESIGN §5.2, §13, §14).

``make_app(store, resolve_account)`` returns a plain WSGI app built only on
the Python 3 standard library. ``store`` is any ``contracts.HallStore``;
``resolve_account(environ)`` is injected by WS-1 and returns a
``contracts.Account`` or ``None``. Unauthenticated page routes redirect to
``/login``; ``/api`` routes answer 401 JSON.

The hall page itself is rendered by the FRONT slice
(``runrit.hall.render.hall_page``); this module only builds the fixed view
model and calls it. No addresses are hardcoded anywhere — the app is a pure
WSGI callable and binds nothing.
"""

from __future__ import annotations

import io
import json
import mimetypes
import urllib.parse
import zipfile
from typing import Optional

from runrit.errors import FileNotInStore, StoreRecoveryRequired
from runrit.hall import contracts
from runrit.hall.contracts import (
    Account,
    AccountKind,
    FileKind,
    FileRec,
    Grant,
    Place,
    Role,
    Sort,
    StoreUsage,
)

_PLACES = {p.value: p for p in Place}
_SORTS = {s.value: s for s in Sort}
_VIEWS = ("cards", "rows")

# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

_ONES = [
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight",
    "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen",
    "sixteen", "seventeen", "eighteen", "nineteen",
]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy",
         "eighty", "ninety"]


def number_words(n: int) -> str:
    """A count in words (§5.2: bulk acts report their count in words)."""
    if n < 0:
        return str(n)
    if n < 20:
        return _ONES[n]
    if n < 100:
        tens, rest = divmod(n, 10)
        return _TENS[tens] + (f"-{_ONES[rest]}" if rest else "")
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        head = f"{_ONES[hundreds]} hundred"
        return head + (f" {number_words(rest)}" if rest else "")
    thousands, rest = divmod(n, 1000)
    head = f"{number_words(thousands)} thousand"
    return head + (f" {number_words(rest)}" if rest else "")


def _wants_json(environ) -> bool:
    accept = environ.get("HTTP_ACCEPT", "") or ""
    return "application/json" in accept


def _json(start_response, status: str, payload) -> list[bytes]:
    body = json.dumps(payload).encode("utf-8")
    start_response(status, [
        ("Content-Type", "application/json; charset=utf-8"),
        ("Content-Length", str(len(body))),
    ])
    return [body]


def _text(start_response, status: str, message: str) -> list[bytes]:
    body = message.encode("utf-8")
    start_response(status, [
        ("Content-Type", "text/plain; charset=utf-8"),
        ("Content-Length", str(len(body))),
    ])
    return [body]


def _error(environ, start_response, status: str, message: str) -> list[bytes]:
    """An error in words — never a stack trace (§13)."""
    if _wants_json(environ) or environ.get("PATH_INFO", "").startswith("/api"):
        return _json(start_response, status, {"error": message})
    return _text(start_response, status, message)


def _redirect(start_response, status: str, location: str) -> list[bytes]:
    start_response(status, [("Location", location), ("Content-Length", "0")])
    return [b""]


def _flash_redirect(start_response, message: str) -> list[bytes]:
    location = "/?flash=" + urllib.parse.quote(message)
    return _redirect(start_response, "303 See Other", location)


def _read_body(environ) -> bytes:
    try:
        length = int(environ.get("CONTENT_LENGTH") or 0)
    except (TypeError, ValueError):
        length = 0
    stream = environ.get("wsgi.input")
    if stream is None or length <= 0:
        return b""
    return stream.read(length)


def _first(params: dict, key: str) -> Optional[str]:
    values = params.get(key)
    return values[0] if values else None


# ---------------------------------------------------------------------------
# Multipart parsing (Python 3.13 has no cgi module — split on the boundary)
# ---------------------------------------------------------------------------


def parse_multipart(body: bytes, content_type: str):
    """Return (fields, files): fields maps name -> [str], files is a list of
    (field_name, filename, bytes) in arrival order."""
    fields: dict[str, list[str]] = {}
    files: list[tuple[str, str, bytes]] = []
    boundary = None
    for piece in content_type.split(";"):
        piece = piece.strip()
        if piece.startswith("boundary="):
            boundary = piece[len("boundary="):].strip().strip('"')
    if not boundary:
        return fields, files
    marker = b"--" + boundary.encode("utf-8")
    for chunk in body.split(marker):
        if not chunk or chunk in (b"--", b"--\r\n"):
            continue
        if chunk.startswith(b"\r\n"):
            chunk = chunk[2:]
        if chunk.endswith(b"\r\n"):
            chunk = chunk[:-2]
        if chunk == b"--":
            continue
        head, sep, data = chunk.partition(b"\r\n\r\n")
        if not sep:
            continue
        headers = {}
        for line in head.decode("utf-8", "replace").split("\r\n"):
            key, _, value = line.partition(":")
            headers[key.strip().lower()] = value.strip()
        disp = headers.get("content-disposition", "")
        params = {}
        for piece in disp.split(";"):
            piece = piece.strip()
            if "=" in piece:
                k, _, v = piece.partition("=")
                params[k.strip()] = v.strip().strip('"')
        name = params.get("name")
        if not name:
            continue
        if "filename" in params:
            if params["filename"]:
                files.append((name, params["filename"], data))
        else:
            fields.setdefault(name, []).append(data.decode("utf-8", "replace"))
    return fields, files


def _form_fields(environ) -> dict[str, list[str]]:
    """Form fields from a POST body, urlencoded or multipart."""
    content_type = environ.get("CONTENT_TYPE", "") or ""
    body = _read_body(environ)
    if content_type.startswith("multipart/form-data"):
        fields, _files = parse_multipart(body, content_type)
        return fields
    parsed = urllib.parse.parse_qs(body.decode("utf-8", "replace"),
                                   keep_blank_values=True)
    return parsed


# ---------------------------------------------------------------------------
# Store-facing helpers
# ---------------------------------------------------------------------------


def _account_info(store, account_id: str) -> dict:
    """Best-effort {name, kind} for an account id.

    The HallStore protocol carries no account register, so if the store
    happens to offer a lookup we use it; otherwise the id itself is the
    name — the hall never invents a name it was not given."""
    for attr in ("account_by_id", "get_account", "account"):
        lookup = getattr(store, attr, None)
        if callable(lookup):
            try:
                found = lookup(account_id)
            except Exception:
                found = None
            if found is not None:
                return {"name": found.name, "kind": found.kind.value}
    accounts = getattr(store, "accounts", None)
    if callable(accounts):
        try:
            for found in accounts():
                if found.id == account_id:
                    return {"name": found.name, "kind": found.kind.value}
        except Exception:
            pass
    return {"name": account_id, "kind": "account"}


def _find_rec(store, account: Account, file_id: str) -> Optional[FileRec]:
    for source in ("visible_files", "trashed_files"):
        try:
            for rec in getattr(store, source)(account):
                if rec.id == file_id:
                    return rec
        except Exception:
            continue
    return None


def _preview(store, account: Account, rec: FileRec) -> str:
    """First ~3 meaningful lines of a Markdown body, or "" (§5.2)."""
    if rec.kind is not FileKind.MARKDOWN:
        return ""
    try:
        text = store.read_bytes(account, rec.id).decode("utf-8", "replace")
    except Exception:
        return ""
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped:
            lines.append(stripped)
        if len(lines) == 3:
            break
    return "\n".join(lines)


def _file_view(store, account: Account, rec: FileRec, starred: set[str],
               grants: list[Grant], hit=None) -> dict:
    holders = [_account_info(store, g.account_id) for g in grants]
    mine = [g for g in grants if g.account_id == account.id]
    strongest = None
    if mine:
        order = {Role.READER: 0, Role.RUNE_KEEPER: 1, Role.STEWARD: 2}
        strongest = max(mine, key=lambda g: order[g.role]).role
    eye = (rec.owner_id != account.id and strongest is Role.READER)
    grantor = None
    if rec.owner_id != account.id and mine:
        grantor = _account_info(store, rec.owner_id)
    return {
        "rec": rec,
        "starred": rec.id in starred,
        "eye": eye,
        "holders": holders,
        "grantor": grantor,
        "preview": _preview(store, account, rec),
        "snippet": hit.snippet if hit is not None else None,
        "in_name": hit.in_name if hit is not None else False,
    }


def _select(store, account: Account, params: dict):
    """Build the selection shared by GET / and GET /api/files.

    Returns (view_model_without_flash, file_views)."""
    place = _PLACES.get(_first(params, "place") or "hall", Place.HALL)
    sort = _SORTS.get(_first(params, "sort") or "last_carved", Sort.LAST_CARVED)
    view = _first(params, "view") or "cards"
    if view not in _VIEWS:
        view = "cards"
    query = _first(params, "q") or ""
    shelf_id = _first(params, "shelf") or None

    shelves = store.shelves(account)
    starred = store.starred_ids(account)
    visible = store.visible_files(account)
    trashed = store.trashed_files(account)
    grants_index = {f.id: store.grants_for(f.id) for f in visible}

    counts = {}
    for p in Place:
        if p is Place.TRASH:
            counts[p.value] = len(trashed)
        else:
            counts[p.value] = len(contracts.place_files(
                visible, account, p, grants_index, starred))

    hits: dict[str, contracts.SearchHit] = {}
    if query and place is not Place.TRASH:
        hit_list = store.search(account, query)
        hits = {h.file.id: h for h in hit_list}
        chosen = [h.file for h in hit_list]
        chosen = contracts.place_files(chosen, account, place,
                                        grants_index, starred)
    elif query:
        needle = query.lower()
        chosen = []
        for rec in trashed:
            snippet = None
            in_name = needle in rec.name.lower()
            if not in_name and rec.kind is FileKind.MARKDOWN:
                try:
                    body = store.read_bytes(account, rec.id).decode(
                        "utf-8", "replace")
                except Exception:
                    body = ""
                for line in body.splitlines():
                    if needle in line.lower():
                        snippet = line.strip()
                        break
                if snippet is None:
                    continue
            elif not in_name:
                continue
            hits[rec.id] = contracts.SearchHit(file=rec, in_name=in_name,
                                               snippet=snippet)
            chosen.append(rec)
    elif place is Place.TRASH:
        chosen = list(trashed)
    else:
        chosen = contracts.place_files(visible, account, place,
                                       grants_index, starred)

    if shelf_id is not None:
        chosen = [f for f in chosen if f.shelf_id == shelf_id]
    chosen = contracts.sorted_files(list(chosen), sort)

    file_views = [
        _file_view(store, account, rec, starred,
                   grants_index.get(rec.id) or store.grants_for(rec.id),
                   hits.get(rec.id))
        for rec in chosen
    ]
    vm = {
        "account": account,
        "place": place.value,
        "shelf_id": shelf_id,
        "shelves": shelves,
        "counts": counts,
        "files": file_views,
        "usage": store.usage(),
        "sort": sort.value,
        "view": view,
        "query": query,
        "flash": _first(params, "flash"),
        "store_down": False,
    }
    return vm, file_views


def _down_vm(account: Account, params: dict) -> dict:
    place = _PLACES.get(_first(params, "place") or "hall", Place.HALL)
    sort = _SORTS.get(_first(params, "sort") or "last_carved", Sort.LAST_CARVED)
    view = _first(params, "view") or "cards"
    if view not in _VIEWS:
        view = "cards"
    return {
        "account": account,
        "place": place.value,
        "shelf_id": _first(params, "shelf") or None,
        "shelves": [],
        "counts": {p.value: 0 for p in Place},
        "files": [],
        "usage": StoreUsage(used_bytes=0, total_bytes=0),
        "sort": sort.value,
        "view": view,
        "query": _first(params, "q") or "",
        "flash": _first(params, "flash"),
        "store_down": True,
    }


def _file_json(store, fv: dict) -> dict:
    rec: FileRec = fv["rec"]
    return {
        "id": rec.id,
        "name": rec.name,
        "kind": rec.kind.value,
        "owner": _account_info(store, rec.owner_id)["name"],
        "owner_id": rec.owner_id,
        "size": rec.size,
        "updated_at": rec.updated_at,
        "starred": fv["starred"],
        "eye": fv["eye"],
        "shelf_id": rec.shelf_id,
        "snippet": fv["snippet"],
        "in_name": fv["in_name"],
    }


_CONTENT_TYPES = {
    FileKind.MARKDOWN: "text/markdown",
    FileKind.AUDIO: "audio/mpeg",
    FileKind.VIDEO: "video/mp4",
    FileKind.IMAGE: "application/octet-stream",
    FileKind.OTHER: "application/octet-stream",
}


def _content_type(rec: FileRec) -> str:
    guessed, _ = mimetypes.guess_type(rec.name)
    if guessed:
        return guessed
    return _CONTENT_TYPES.get(rec.kind, "application/octet-stream")


def _disposition(filename: str) -> str:
    quoted = filename.replace('"', "'")
    star = urllib.parse.quote(filename)
    return f"attachment; filename=\"{quoted}\"; filename*=UTF-8''{star}"


# ---------------------------------------------------------------------------
# The app
# ---------------------------------------------------------------------------


def make_app(store, resolve_account):
    """Build the Hall WSGI app around a HallStore and an account resolver."""

    def hall_page(environ, start_response):
        params = urllib.parse.parse_qs(environ.get("QUERY_STRING", ""),
                                       keep_blank_values=True)
        account = environ["_account"]
        try:
            vm, _views = _select(store, account, params)
        except Exception:
            vm = _down_vm(account, params)
        import importlib
        render = importlib.import_module("runrit.hall.render")
        html = render.hall_page(vm)
        body = html.encode("utf-8") if isinstance(html, str) else bytes(html)
        start_response("200 OK", [
            ("Content-Type", "text/html; charset=utf-8"),
            ("Content-Length", str(len(body))),
        ])
        return [body]

    def api_files(environ, start_response):
        params = urllib.parse.parse_qs(environ.get("QUERY_STRING", ""),
                                       keep_blank_values=True)
        account = environ["_account"]
        try:
            _vm, views = _select(store, account, params)
        except Exception:
            return _json(start_response, "503 Service Unavailable",
                         {"error": "The store cannot be reached just now. "
                                   "Try again in a moment."})
        return _json(start_response, "200 OK",
                     {"files": [_file_json(store, fv) for fv in views]})

    def take_copy(environ, start_response, file_id: str):
        account = environ["_account"]
        rec = _find_rec(store, account, file_id)
        if rec is None:
            return _error(environ, start_response, "404 Not Found",
                          "No file with that id is visible in this hall.")
        try:
            data = store.read_bytes(account, file_id)
        except PermissionError as exc:
            return _error(environ, start_response, "403 Forbidden",
                          str(exc) or "You may not take a copy of this file.")
        except (KeyError, FileNotFoundError, LookupError):
            return _error(environ, start_response, "404 Not Found",
                          "No file with that id is visible in this hall.")
        start_response("200 OK", [
            ("Content-Type", _content_type(rec)),
            ("Content-Disposition", _disposition(rec.name)),
            ("Content-Length", str(len(data))),
        ])
        return [data]

    def bulk_copies(environ, start_response):
        account = environ["_account"]
        params = urllib.parse.parse_qs(environ.get("QUERY_STRING", ""),
                                       keep_blank_values=True)
        file_ids = params.get("file_id", [])
        if not file_ids:
            return _error(environ, start_response, "400 Bad Request",
                          "Name at least one file to take copies of.")
        buffer = io.BytesIO()
        used_names: dict[str, int] = {}
        taken = 0
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for file_id in file_ids:
                rec = _find_rec(store, account, file_id)
                if rec is None:
                    continue
                try:
                    data = store.read_bytes(account, file_id)
                except Exception:
                    continue
                name = rec.name
                if name in used_names:
                    used_names[name] += 1
                    stem, dot, ext = name.partition(".")
                    name = (f"{stem} ({used_names[name]}).{ext}" if dot
                            else f"{name} ({used_names[name]})")
                else:
                    used_names[name] = 1
                archive.writestr(name, data)
                taken += 1
        if taken == 0:
            if len(file_ids) == 1:
                return _error(environ, start_response, "404 Not Found",
                              "No file with that id is visible in this hall.")
            return _error(environ, start_response, "404 Not Found",
                          "None of those files is visible in this hall.")
        body = buffer.getvalue()
        start_response("200 OK", [
            ("Content-Type", "application/zip"),
            ("Content-Disposition", _disposition("runrit-copies.zip")),
            ("Content-Length", str(len(body))),
        ])
        return [body]

    def upload(environ, start_response):
        account = environ["_account"]
        content_type = environ.get("CONTENT_TYPE", "") or ""
        body = _read_body(environ)
        outcomes = []
        if content_type.startswith("multipart/form-data"):
            fields, files = parse_multipart(body, content_type)
            shelf_id = _first(fields, "shelf_id") or None
            for _field, filename, data in files:
                try:
                    outcome = store.upload(account, filename,
                                           io.BytesIO(data), shelf_id)
                except Exception as exc:  # one bad file never sinks the batch
                    outcome = contracts.UploadOutcome(
                        name=filename, ok=False,
                        reason=str(exc) or "the store turned it away")
                outcomes.append({
                    "name": outcome.name,
                    "ok": outcome.ok,
                    "file_id": outcome.file_id,
                    "reason": outcome.reason,
                })
        if _wants_json(environ):
            return _json(start_response, "200 OK", {"outcomes": outcomes})
        added = [o["name"] for o in outcomes if o["ok"]]
        turned = [o for o in outcomes if not o["ok"]]
        parts = []
        if added:
            parts.append("Added: " + ", ".join(added) + ".")
        for o in turned:
            reason = o["reason"] or "the store turned it away"
            parts.append(f"Turned away: {o['name']} ({reason}).")
        if not parts:
            parts.append("No files arrived with that upload.")
        return _flash_redirect(start_response, " ".join(parts))

    # -- acts ---------------------------------------------------------------

    def _act_result(environ, start_response, message: str, count=None):
        if _wants_json(environ):
            payload = {"ok": True, "message": message}
            if count is not None:
                payload["count"] = count
            return _json(start_response, "200 OK", payload)
        return _flash_redirect(start_response, message)

    def _bulk(environ, start_response, file_ids, verb_past, do_one, noun):
        done = 0
        failures = []
        saw_permission = False
        for file_id in file_ids:
            rec = _find_rec(store, environ["_account"], file_id)
            if rec is None:
                failures.append(file_id)
                continue
            try:
                do_one(file_id)
                done += 1
            except PermissionError:
                saw_permission = True
                failures.append(file_id)
            except (KeyError, FileNotFoundError, LookupError):
                failures.append(file_id)
        if done == 0 and failures:
            if saw_permission:
                return _error(environ, start_response, "403 Forbidden",
                              f"You have not the passage to {noun} "
                              "those files.")
            if len(file_ids) == 1:
                return _error(environ, start_response, "404 Not Found",
                              "No file with that id is visible in this hall.")
            return _error(environ, start_response, "404 Not Found",
                          "None of those files is visible in this hall.")
        word = "file" if done == 1 else "files"
        message = f"{verb_past} {number_words(done)} {word}."
        if failures:
            message += (f" {number_words(len(failures))} could not be "
                        "done and were left as they were.")
        return _act_result(environ, start_response, message, count=done)

    def act(environ, start_response, action: str):
        account = environ["_account"]
        fields = _form_fields(environ)
        file_ids = fields.get("file_id", [])
        file_id = file_ids[0] if file_ids else None

        def need_file():
            if not file_id:
                return None, _error(
                    environ, start_response, "400 Bad Request",
                    "Name the file this act is for.")
            rec = _find_rec(store, account, file_id)
            if rec is None:
                return None, _error(
                    environ, start_response, "404 Not Found",
                    "No file with that id is visible in this hall.")
            return rec, None

        try:
            if action == "rename":
                rec, err = need_file()
                if err:
                    return err
                new_name = _first(fields, "name")
                if not new_name:
                    return _error(environ, start_response, "400 Bad Request",
                                  "Give the file its new name.")
                renamed = store.rename(account, file_id, new_name)
                return _act_result(environ, start_response,
                                   f"Renamed the file to {renamed.name}. "
                                   "Its id — and every share — is unchanged.")
            if action == "move":
                shelf_id = _first(fields, "shelf_id") or None
                if len(file_ids) > 1:
                    return _bulk(
                        environ, start_response, file_ids, "Moved",
                        lambda fid: store.move_to_shelf(account, fid, shelf_id),
                        "move")
                rec, err = need_file()
                if err:
                    return err
                moved = store.move_to_shelf(account, file_id, shelf_id)
                if shelf_id is None:
                    dest = "the hall floor"
                else:
                    shelf = next((s for s in store.shelves(account)
                                  if s.id == shelf_id), None)
                    dest = f"the shelf {shelf.name}" if shelf else "that shelf"
                return _act_result(environ, start_response,
                                   f"Moved {moved.name} to {dest}.")
            if action in ("star", "unstar"):
                starred = action == "star"
                if len(file_ids) > 1:
                    return _bulk(
                        environ, start_response, file_ids,
                        "Starred" if starred else "Unstarred",
                        lambda fid: store.set_starred(account, fid, starred),
                        "star")
                rec, err = need_file()
                if err:
                    return err
                store.set_starred(account, file_id, starred)
                verb = "Starred" if starred else "Unstarred"
                return _act_result(environ, start_response,
                                   f"{verb} {rec.name}.")
            if action == "copy":
                rec, err = need_file()
                if err:
                    return err
                made = store.make_copy(account, file_id)
                return _act_result(environ, start_response,
                                   f"Made a copy of {rec.name}: {made.name}.")
            if action == "trash":
                return _bulk(environ, start_response, file_ids,
                             "Moved to Trash",
                             lambda fid: store.trash(account, fid), "trash")
            if action == "restore":
                try:
                    return _bulk(environ, start_response, file_ids,
                                 "Brought back from Trash",
                                 lambda fid: store.restore(account, fid),
                                 "restore")
                except FileNotInStore as exc:
                    return _error(environ, start_response, "409 Conflict",
                                  f"{exc} {exc.remedy or ''}".strip())
            if action == "purge":
                # The agent bar is about the HAND, not the file (§14
                # decision 4, §10.5): an agent account is refused before
                # any file is looked up, so the refusal never leaks
                # whether a file stands in the Trash.
                if account.kind is AccountKind.AGENT:
                    return _error(
                        environ, start_response, "403 Forbidden",
                        "Purge refused: agent hands are barred from "
                        "emptying files for good — that act belongs to "
                        "the file's owner or a hall-warden, twice-confirmed.")
                rec, err = need_file()
                if err:
                    return err
                confirmed_twice = (
                    _first(fields, "confirm1") == "yes"
                    and _first(fields, "confirm2") == "yes")
                if not confirmed_twice:
                    return _error(
                        environ, start_response, "403 Forbidden",
                        "Purge refused: emptying a file for good must be "
                        "confirmed twice — both confirmations must say yes.")
                store.purge(account, file_id, confirmed_twice=True)
                return _act_result(environ, start_response,
                                   f"Purged {rec.name} for good.")
            return _error(environ, start_response, "400 Bad Request",
                          f"There is no act called {action} in this hall.")
        except StoreRecoveryRequired as exc:
            return _error(environ, start_response, "503 Service Unavailable",
                          str(exc))
        except PermissionError as exc:
            return _error(environ, start_response, "403 Forbidden",
                          str(exc) or "You have not the passage for that act.")
        except (KeyError, FileNotFoundError, LookupError):
            return _error(environ, start_response, "404 Not Found",
                          "No file with that id is visible in this hall.")

    # -- the New menu's doors (§5.2) -----------------------------------------
    # The rail's New menu names four doors; every one must open somewhere
    # honest (Law 2). Creation itself rides the store contract's upload;
    # shelf-growing rides the store's seeding surface until WS-1/WS-2 give
    # it a protocol name — a store without one says so in words (501).

    def _door_page(start_response, title: str, inner: str):
        page = (
            "<!DOCTYPE html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, "
            "initial-scale=1\">"
            f"<title>{title} — Rúnrit</title></head><body>"
            f"<h1>{title}</h1>{inner}"
            "<p><a href=\"/\">Back to the hall</a></p>"
            "</body></html>")
        body = page.encode("utf-8")
        start_response("200 OK", [
            ("Content-Type", "text/html; charset=utf-8"),
            ("Content-Length", str(len(body))),
        ])
        return [body]

    def new_file(environ, start_response):
        account = environ["_account"]
        fields = _form_fields(environ)
        name = (_first(fields, "name") or "untitled.md").strip()
        if not name:
            name = "untitled.md"
        if "." not in name.rsplit("/", 1)[-1]:
            name += ".md"
        title = name.rsplit(".", 1)[0].replace("-", " ").replace("_", " ")
        starter = f"# {title}\n\n".encode("utf-8")
        outcome = store.upload(account, name, io.BytesIO(starter))
        if not outcome.ok:
            return _error(environ, start_response, "400 Bad Request",
                          outcome.reason or "The file could not be created.")
        return _act_result(environ, start_response,
                           f"Created {outcome.name}.")

    def new_shelf(environ, start_response):
        account = environ["_account"]
        fields = _form_fields(environ)
        name = (_first(fields, "name") or "").strip()
        if not name:
            return _error(environ, start_response, "400 Bad Request",
                          "Name the shelf first.")
        add_shelf = getattr(store, "add_shelf", None)
        if not callable(add_shelf):
            return _error(environ, start_response, "501 Not Implemented",
                          "This store cannot grow shelves yet — shelf "
                          "keeping is being woven by the store's own crew.")
        shelf = add_shelf(account, name)
        return _act_result(environ, start_response,
                           f"New shelf {shelf.name} stands in the rail.")

    # -- routing --------------------------------------------------------------

    def app(environ, start_response):
        method = environ.get("REQUEST_METHOD", "GET").upper()
        path = environ.get("PATH_INFO", "/") or "/"

        if path == "/login":
            if method == "GET":
                return _text(start_response, "200 OK",
                             "The door of the hall. Sign in with your "
                             "hall-name and password.")
            return _error(environ, start_response, "405 Method Not Allowed",
                          "That door does not open that way.")

        account = resolve_account(environ)
        if account is None:
            if path.startswith("/api"):
                return _json(start_response, "401 Unauthorized",
                             {"error": "Sign in to the hall first."})
            if _wants_json(environ) and method != "GET":
                return _json(start_response, "401 Unauthorized",
                             {"error": "Sign in to the hall first."})
            return _redirect(start_response, "302 Found", "/login")
        environ["_account"] = account

        if method == "GET" and path == "/":
            return hall_page(environ, start_response)
        if method == "GET" and path == "/api/files":
            return api_files(environ, start_response)
        if method == "GET" and path == "/bulk/copies":
            return bulk_copies(environ, start_response)
        if method == "POST" and path == "/upload":
            return upload(environ, start_response)
        if method == "GET" and path.startswith("/file/") \
                and path.endswith("/copy"):
            file_id = path[len("/file/"):-len("/copy")].strip("/")
            if file_id and "/" not in file_id:
                return take_copy(environ, start_response, file_id)
        if method == "GET" and path in ("/act/new", "/act/new-shelf",
                                        "/act/upload", "/act/upload-media"):
            if path == "/act/new":
                return _door_page(
                    start_response, "New Markdown file",
                    "<form method=\"post\" action=\"/act/new\">"
                    "<label>File name <input name=\"name\" required "
                    "placeholder=\"my-notes.md\"></label>"
                    "<button type=\"submit\">Create the file</button></form>")
            if path == "/act/new-shelf":
                return _door_page(
                    start_response, "New shelf",
                    "<form method=\"post\" action=\"/act/new-shelf\">"
                    "<label>Shelf name <input name=\"name\" required></label>"
                    "<button type=\"submit\">Raise the shelf</button></form>")
            accept = (" accept=\"image/*,audio/*,video/*\""
                      if path.endswith("media") else "")
            return _door_page(
                start_response, "Upload a file",
                "<form method=\"post\" action=\"/upload\" "
                "enctype=\"multipart/form-data\">"
                f"<label>Files <input type=\"file\" name=\"files\" "
                f"multiple{accept}></label>"
                "<button type=\"submit\">Add to the Store</button></form>")
        if method == "POST" and path == "/act/new":
            return new_file(environ, start_response)
        if method == "POST" and path == "/act/new-shelf":
            return new_shelf(environ, start_response)
        if method == "POST" and path.startswith("/act/"):
            action = path[len("/act/"):].strip("/")
            if action and "/" not in action:
                return act(environ, start_response, action)
        return _error(environ, start_response, "404 Not Found",
                      "There is no such room in this hall.")

    return app
